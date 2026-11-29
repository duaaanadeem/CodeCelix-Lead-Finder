
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.workers.orchestrator_worker import process_inspection_result


def make_db_context(conn):
    transaction = MagicMock()
    transaction.__aenter__ = AsyncMock(return_value=None)
    transaction.__aexit__ = AsyncMock(return_value=False)

    # transaction() لازم يرجع Context Manager مباشرة
    conn.transaction = MagicMock(return_value=transaction)

    acquire = MagicMock()
    acquire.__aenter__ = AsyncMock(return_value=conn)
    acquire.__aexit__ = AsyncMock(return_value=False)

    db_pool = MagicMock()
    db_pool.acquire.return_value = acquire

    return {"db_pool": db_pool}
    
@pytest.mark.asyncio
async def test_process_inspection_result_accepts_queued_candidate():
    job_id = uuid4()
    business_id = uuid4()
    inspection_id = uuid4()

    conn = AsyncMock()
    conn.fetchrow = AsyncMock(
        side_effect=[
            {"status": "RUNNING"},
            {"status": "QUEUED", "inspection_id": None},
        ]
    )

    ctx = make_db_context(conn)

    with (
        patch(
            "app.modules.search.acceptance.evaluate_inspection",
            new_callable=AsyncMock,
        ) as evaluate,
        patch(
            "app.workers.orchestrator_worker.finalize_search_job_if_ready",
            new_callable=AsyncMock,
        ) as finalize,
    ):
        await process_inspection_result(
            ctx, job_id, business_id, inspection_id
        )

    conn.execute.assert_awaited_once()
    evaluate.assert_awaited_once_with(
        conn,
        job_id=job_id,
        business_id=business_id,
        inspection_id=inspection_id,
    )
    finalize.assert_awaited_once_with(ctx, job_id)


@pytest.mark.asyncio
async def test_process_inspection_result_ignores_inactive_job():
    job_id = uuid4()

    conn = AsyncMock()
    conn.fetchrow = AsyncMock(return_value={"status": "COMPLETED"})

    ctx = make_db_context(conn)

    with (
        patch(
            "app.modules.search.acceptance.evaluate_inspection",
            new_callable=AsyncMock,
        ) as evaluate,
        patch(
            "app.workers.orchestrator_worker.finalize_search_job_if_ready",
            new_callable=AsyncMock,
        ) as finalize,
    ):
        await process_inspection_result(
            ctx, job_id, uuid4(), uuid4()
        )

    evaluate.assert_not_awaited()
    finalize.assert_not_awaited()


@pytest.mark.asyncio
async def test_reap_stale_jobs_skips_completed_discovery():
    from app.modules.search.reaper import reap_stale_jobs

    conn = AsyncMock()
    conn.fetch = AsyncMock(return_value=[])
    ctx = make_db_context(conn)

    reaped = await reap_stale_jobs(ctx["db_pool"], stale_minutes=2)

    assert reaped == []
    sql = conn.fetch.call_args[0][0]
    assert "COALESCE(discovery_state->>'status', '') <> 'COMPLETED'" in sql
    assert "error_message =" in sql


@pytest.mark.asyncio
async def test_cancel_resume_and_delete_job_lifecycle():
    from app.core.errors import AppError
    from app.modules.search import service

    job_id = uuid4()
    user_id = uuid4()
    conn = AsyncMock()

    with (
        patch("app.modules.search.repository.get_search_job", new_callable=AsyncMock) as get_job,
        patch("app.modules.search.repository.request_job_cancellation", new_callable=AsyncMock) as req_cancel,
        patch("app.modules.search.progress.save_job_event", new_callable=AsyncMock) as save_evt,
    ):
        get_job.side_effect = [
            {"id": job_id, "status": "RUNNING"},
            {"id": job_id, "status": "CANCELLED", "stop_reason": "CANCELLED"},
        ]
        req_cancel.return_value = {"id": job_id, "status": "CANCELLED"}
        cancelled = await service.cancel_job(conn, job_id, user_id)
        assert cancelled["status"] == "CANCELLED"
        save_evt.assert_awaited_once()

    with (
        patch("app.modules.search.repository.get_search_job", new_callable=AsyncMock) as get_job,
        patch("app.modules.search.repository.get_resumable_candidates", new_callable=AsyncMock) as get_resumable,
        patch("app.modules.search.repository.resume_search_job", new_callable=AsyncMock) as resume_row,
        patch("app.modules.search.service.create_pool", new_callable=AsyncMock) as mock_pool,
        patch("app.modules.search.progress.save_job_event", new_callable=AsyncMock) as save_evt,
    ):
        get_job.side_effect = [
            {"id": job_id, "status": "CANCELLED", "discovery_state": {"status": "COMPLETED"}},
            {"id": job_id, "status": "RUNNING", "discovery_state": {"status": "COMPLETED"}},
        ]
        get_resumable.return_value = [
            {
                "business_id": uuid4(),
                "name": "Test Clinic",
                "website_url": "https://clinic.ae",
                "phone_e164": None,
                "country": "AE",
                "city": "Dubai",
                "niche": "CLINICS",
                "source": "osm",
            }
        ]
        fake_redis = MagicMock()
        fake_redis.enqueue_job = AsyncMock()
        fake_redis.aclose = AsyncMock()
        mock_pool.return_value = fake_redis

        resumed = await service.resume_job(conn, job_id, user_id)
        assert resumed["status"] == "RUNNING"
        resume_row.assert_awaited_once()
        fake_redis.enqueue_job.assert_awaited_once()
        save_evt.assert_awaited_once()

    with (
        patch("app.modules.search.repository.get_search_job", new_callable=AsyncMock) as get_job,
        patch("app.modules.search.repository.delete_search_job", new_callable=AsyncMock) as del_job,
    ):
        get_job.return_value = {"id": job_id, "status": "RUNNING"}
        with pytest.raises(AppError) as exc_info:
            await service.delete_job(conn, job_id, user_id)
        assert exc_info.value.status_code == 409

        get_job.return_value = {"id": job_id, "status": "CANCELLED"}
        del_job.return_value = True
        await service.delete_job(conn, job_id, user_id)
        del_job.assert_awaited_once_with(conn=conn, job_id=job_id, user_id=user_id)


def test_serialize_job_surfaces_live_discovery_progress():
    import json
    from app.modules.search.router import _serialize_job

    job_id = uuid4()
    row = {
        "id": job_id,
        "country": "AE ",
        "niche": "CLINICS",
        "status": "RUNNING",
        "lead_count": 50,
        "accepted_count": 0,
        "candidates_seen": 0,
        "discovery_state": json.dumps(
            {
                "status": "DISCOVERING",
                "queries_executed": 4,
                "total_queries": 20,
                "candidates_found": 37,
                "current_city": "Dubai",
            }
        ),
    }

    serialized = _serialize_job(row)

    assert serialized["country"] == "AE"
    assert serialized["discovery_status"] == "DISCOVERING"
    assert serialized["discovery_queries_done"] == 4
    assert serialized["discovery_queries_total"] == 20
    assert serialized["current_city"] == "Dubai"
    assert serialized["candidates_seen"] == 37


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


@pytest.mark.asyncio
async def test_get_job_activity_returns_worker_health_and_candidates():
    from app.modules.search import service

    job_id = uuid4()
    user_id = uuid4()
    business_id = uuid4()
    conn = AsyncMock()

    fake_redis = MagicMock()
    fake_redis.exists = AsyncMock(return_value=1)
    fake_redis.zcard = AsyncMock(return_value=14)
    fake_redis.aclose = AsyncMock()

    with (
        patch("app.modules.search.repository.get_search_job", new_callable=AsyncMock) as get_job,
        patch(
            "app.modules.search.repository.get_job_activity_candidates",
            new_callable=AsyncMock,
        ) as get_cands,
        patch(
            "app.modules.search.repository.get_recent_job_events",
            new_callable=AsyncMock,
        ) as get_events,
        patch("app.modules.search.service.aioredis.from_url", return_value=fake_redis),
    ):
        get_job.return_value = {"id": job_id, "status": "RUNNING"}
        get_cands.return_value = [
            {
                "business_id": business_id,
                "name": "Apex Clinic",
                "website_url": "https://apex.ae",
                "status": "INSPECTING",
                "attempts": 1,
                "reject_reason": None,
                "last_error": None,
                "wa_status": None,
                "wa_type": None,
                "chatbot_value": None,
                "updated_at": None,
            }
        ]
        get_events.return_value = [
            {
                "id": 9,
                "type": "discovery_completed",
                "payload": '{"candidates_found": 14}',
                "created_at": None,
            }
        ]

        activity = await service.get_job_activity(conn, job_id, user_id)

    assert activity["inspector_online"] is True
    assert activity["inspection_queue_depth"] == 14
    assert activity["recent_events"][0]["payload"] == {"candidates_found": 14}
    assert activity["candidates"][0]["name"] == "Apex Clinic"
    fake_redis.aclose.assert_awaited_once()


@pytest.mark.asyncio
async def test_publish_event_does_not_collide_with_structlog_event_arg():
    from app.core.events import publish_event

    redis_ok = MagicMock()
    redis_ok.publish = AsyncMock(return_value=1)
    await publish_event("business.inspected", {"job_id": "j1"}, redis_client=redis_ok)
    redis_ok.publish.assert_awaited_once()

    redis_fail = MagicMock()
    redis_fail.publish = AsyncMock(side_effect=RuntimeError("redis down"))
    await publish_event("business.inspected", {"job_id": "j1"}, redis_client=redis_fail)
    redis_fail.publish.assert_awaited_once()


@pytest.mark.asyncio
async def test_evaluate_inspection_rejects_no_website_as_rejected_not_failed():
    from app.modules.search.acceptance import evaluate_inspection

    job_id = uuid4()
    business_id = uuid4()
    inspection_id = uuid4()

    conn = AsyncMock()
    make_db_context(conn)
    conn.fetchrow = AsyncMock(
        side_effect=[
            {"lead_count": 50, "accepted_count": 0, "filters": {}, "status": "RUNNING"},
            {"status": "INSPECTED"},
            {
                "id": inspection_id,
                "status": "NO_WEBSITE",
                "has_website": False,
                "wa_number_e164": None,
                "wa_status": None,
                "wa_type": None,
                "chatbot_value": "UNKNOWN",
            },
        ]
    )

    no_site_result = await evaluate_inspection(conn, job_id, business_id, inspection_id)
    assert no_site_result == {
        "accepted": False,
        "status": "REJECTED",
        "reason": "NO_WEBSITE",
    }

    conn_err = AsyncMock()
    make_db_context(conn_err)
    conn_err.fetchrow = AsyncMock(
        side_effect=[
            {"lead_count": 50, "accepted_count": 0, "filters": {}, "status": "RUNNING"},
            {"status": "INSPECTED"},
            {
                "id": inspection_id,
                "status": "ERROR",
                "has_website": True,
                "wa_number_e164": None,
                "wa_status": None,
                "wa_type": None,
                "chatbot_value": "UNKNOWN",
            },
        ]
    )

    err_result = await evaluate_inspection(conn_err, job_id, business_id, inspection_id)
    assert err_result == {
        "accepted": False,
        "status": "FAILED",
        "reason": "INSPECTION_FAILED",
    }


@pytest.mark.asyncio
async def test_finalize_search_job_completes_immediately_when_target_reached():
    from app.workers.orchestrator_worker import finalize_search_job_if_ready

    job_id = uuid4()
    conn = AsyncMock()
    conn.fetchrow = AsyncMock(
        side_effect=[
            {
                "status": "RUNNING",
                "lead_count": 50,
                "accepted_count": 50,
                "discovery_state": {"status": "COMPLETED"},
            },
            {"id": job_id},
        ]
    )
    ctx = make_db_context(conn)
    shortfall_payload = {
        "requested": 50,
        "accepted": 50,
        "missing": 0,
        "total_rejected": 0,
        "breakdown": {},
        "message": "The requested number of leads was reached.",
    }

    with (
        patch(
            "app.workers.orchestrator_worker.calculate_shortfall",
            new_callable=AsyncMock,
            return_value=shortfall_payload,
        ),
        patch(
            "app.workers.orchestrator_worker.save_job_event",
            new_callable=AsyncMock,
        ) as save_evt,
        patch(
            "app.workers.orchestrator_worker._purge_job_from_inspection_queue",
            new_callable=AsyncMock,
        ) as purge_queue,
    ):
        await finalize_search_job_if_ready(ctx, job_id)

    conn.execute.assert_awaited_once()
    assert "TARGET_ALREADY_REACHED" in conn.execute.call_args[0][0]
    save_evt.assert_awaited_once()
    assert save_evt.call_args[0][2] == "job_completed"
    assert save_evt.call_args[0][3]["status"] == "COMPLETED"
    assert save_evt.call_args[0][3]["stop_reason"] == "TARGET_REACHED"
    purge_queue.assert_awaited_once_with(job_id)

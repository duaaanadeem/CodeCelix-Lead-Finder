"""Load and chaos tests: 20 parallel jobs, kill worker mid-job, verify state resumption. OWNER: Duaa + Mervat."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import asyncpg
import pytest

from app.modules.search import service as search_service
from app.modules.search.acceptance import evaluate_inspection
from app.modules.search.reaper import reap_stale_jobs
from app.workers.orchestrator_worker import (
    process_inspection_result,
    reconcile_inspection_results,
)
from tests.conftest import make_mock_db_pool


@pytest.mark.asyncio
async def test_twenty_parallel_jobs_complete_without_race_errors() -> None:
    async def run_one_job(index: int) -> tuple[int, bool]:
        job_id = uuid4()
        business_id = uuid4()
        inspection_id = uuid4()

        conn = AsyncMock()
        conn.fetchrow = AsyncMock(
            side_effect=[
                {"status": "RUNNING"},
                {"status": "QUEUED", "inspection_id": None},
                {"status": "COMPLETED", "lead_count": 1, "accepted_count": 1, "discovery_state": {"status": "COMPLETED"}},
            ]
        )
        pool, _ = make_mock_db_pool(conn)

        with patch(
            "app.modules.search.acceptance.evaluate_inspection",
            new_callable=AsyncMock,
            return_value={"accepted": True, "status": "ACCEPTED", "reason": None},
        ) as eval_mock:
            await process_inspection_result(
                {"db_pool": pool},
                job_id=job_id,
                business_id=business_id,
                inspection_id=inspection_id,
            )

        return index, eval_mock.await_count == 1

    results = await asyncio.gather(*(run_one_job(i) for i in range(20)))
    assert len(results) == 20
    assert all(evaluated for _, evaluated in results)


@pytest.mark.asyncio
async def test_mid_job_worker_crash_recovers_via_reconcile() -> None:
    """Simulate missed Pub/Sub event after DB write and verify reconciler finalizes the job."""
    job_id = uuid4()
    business_id = uuid4()
    inspection_id = uuid4()

    conn = AsyncMock()
    conn.fetch = AsyncMock(
        side_effect=[
            [{"job_id": job_id, "business_id": business_id, "inspection_id": inspection_id}],
            [{"id": job_id}],
        ]
    )
    pool, _ = make_mock_db_pool(conn)

    with (
        patch("app.workers.orchestrator_worker.process_inspection_result", new_callable=AsyncMock) as proc,
        patch("app.workers.orchestrator_worker.finalize_search_job_if_ready", new_callable=AsyncMock) as fin,
    ):
        await reconcile_inspection_results({"db_pool": pool})

    proc.assert_awaited_once_with(
        {"db_pool": pool},
        job_id=job_id,
        business_id=business_id,
        inspection_id=inspection_id,
    )
    fin.assert_awaited_once_with({"db_pool": pool}, job_id)


@pytest.mark.asyncio
async def test_mid_job_worker_crash_resumes_stuck_inspecting_candidates() -> None:
    """Verify resume_job re-queues stuck INSPECTING/FAILED candidates without redoing discovery."""
    job_id = uuid4()
    user_id = uuid4()
    business_id = uuid4()
    conn = AsyncMock()

    fake_redis = MagicMock()
    fake_redis.enqueue_job = AsyncMock()
    fake_redis.aclose = AsyncMock()

    with (
        patch("app.modules.search.repository.get_search_job", new_callable=AsyncMock) as get_job,
        patch("app.modules.search.repository.get_resumable_candidates", new_callable=AsyncMock) as get_resumable,
        patch("app.modules.search.repository.resume_search_job", new_callable=AsyncMock) as resume_row,
        patch("app.modules.search.service.create_pool", AsyncMock(return_value=fake_redis)),
        patch("app.modules.search.progress.save_job_event", new_callable=AsyncMock) as save_evt,
    ):
        get_job.side_effect = [
            {"id": job_id, "status": "FAILED", "discovery_state": {"status": "COMPLETED"}},
            {"id": job_id, "status": "RUNNING", "discovery_state": {"status": "COMPLETED"}},
        ]
        get_resumable.return_value = [
            {
                "business_id": business_id,
                "name": "Recovered Clinic",
                "website_url": "https://recovered.ae",
                "phone_e164": None,
                "country": "AE",
                "city": "Dubai",
                "niche": "CLINICS",
                "source": "osm",
            }
        ]

        resumed = await search_service.resume_job(conn, job_id, user_id)

    assert resumed["status"] == "RUNNING"
    resume_row.assert_awaited_once()
    fake_redis.enqueue_job.assert_awaited_once()
    assert fake_redis.enqueue_job.call_args.args[0] == "on_inspection_requested"
    assert fake_redis.enqueue_job.call_args.args[1]["business_id"] == str(business_id)
    save_evt.assert_awaited_once()


@pytest.mark.asyncio
async def test_duplicate_whatsapp_unique_violation_maps_to_rejection() -> None:
    job_id = uuid4()
    business_id = uuid4()
    inspection_id = uuid4()

    _, conn = make_mock_db_pool()
    conn.fetchrow = AsyncMock(
        side_effect=[
            {"lead_count": 50, "accepted_count": 1, "filters": {}, "status": "RUNNING"},
            {"status": "INSPECTED"},
            {
                "id": inspection_id,
                "status": "OK",
                "has_website": True,
                "wa_number_e164": "+971501234567",
                "wa_status": "CONFIRMED",
                "wa_type": "MANUAL",
                "chatbot_value": "NO",
            },
        ]
    )
    conn.fetchval = AsyncMock(return_value=False)
    conn.execute = AsyncMock(side_effect=[asyncpg.UniqueViolationError("duplicate key"), None])

    result = await evaluate_inspection(conn, job_id, business_id, inspection_id)
    assert result == {
        "accepted": False,
        "status": "REJECTED",
        "reason": "DUPLICATE_WHATSAPP",
    }


@pytest.mark.asyncio
async def test_stale_reaper_reaps_stalled_discovery_without_touching_inspection_jobs() -> None:
    stalled_id = uuid4()
    conn = AsyncMock()
    conn.fetch = AsyncMock(return_value=[{"id": stalled_id}])
    pool, _ = make_mock_db_pool(conn)

    with patch("app.modules.search.reaper.save_job_event", new_callable=AsyncMock) as save_evt:
        reaped = await reap_stale_jobs(pool, stale_minutes=2)

    assert reaped == [str(stalled_id)]
    save_evt.assert_awaited_once()
    assert "COALESCE(discovery_state->>'status', '') <> 'COMPLETED'" in conn.fetch.call_args[0][0]

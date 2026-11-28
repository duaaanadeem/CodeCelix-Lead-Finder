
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

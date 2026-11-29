from unittest.mock import AsyncMock

import pytest

from app.workers import inspector_worker


@pytest.mark.asyncio
async def test_worker_lifecycle_opens_and_closes_database_and_redis(monkeypatch):
    init_db = AsyncMock()
    init_redis = AsyncMock()
    close_db = AsyncMock()
    close_redis = AsyncMock()
    monkeypatch.setattr(inspector_worker, "init_db_pool", init_db)
    monkeypatch.setattr(inspector_worker, "init_redis", init_redis)
    monkeypatch.setattr(inspector_worker, "close_db_pool", close_db)
    monkeypatch.setattr(inspector_worker, "close_redis", close_redis)

    await inspector_worker.startup({})
    await inspector_worker.shutdown({})

    init_db.assert_awaited_once()
    init_redis.assert_awaited_once()
    close_db.assert_awaited_once()
    close_redis.assert_awaited_once()


@pytest.mark.asyncio
async def test_worker_closes_database_if_redis_startup_fails(monkeypatch):
    init_db = AsyncMock()
    init_redis = AsyncMock(side_effect=RuntimeError("redis unavailable"))
    close_db = AsyncMock()
    monkeypatch.setattr(inspector_worker, "init_db_pool", init_db)
    monkeypatch.setattr(inspector_worker, "init_redis", init_redis)
    monkeypatch.setattr(inspector_worker, "close_db_pool", close_db)

    with pytest.raises(RuntimeError, match="redis unavailable"):
        await inspector_worker.startup({})

    close_db.assert_awaited_once()


def test_worker_registers_inspection_handler_and_queue():
    assert inspector_worker.WorkerSettings.queue_name == "leadfinder:inspection"
    assert [
        function.__name__
        for function in inspector_worker.WorkerSettings.functions
    ] == ["on_inspection_requested"]

"""FastAPI application factory and lifecycle coordinator.

OWNER: Muhammad Ali (Database & Auth)
"""

from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from app.core.config import settings
from app.core.db import init_db_pool, close_db_pool, check_db_health
from app.core.deps import get_current_user
from app.core.redis import init_redis, close_redis
from app.core.logging import setup_logging, logger
from app.core.errors import AppError, app_error_handler
from app.core.storage import get_local_evidence_path
from app.modules.identity import auth_router, admin_router
from app.modules.market import market_router, market_admin_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup and shutdown coordinator."""
    setup_logging()
    logger.info("Application starting up...", environment=settings.ENVIRONMENT)
    await init_db_pool()
    logger.info("Database connection pool initialized")
    try:
        await init_redis()
        logger.info("Redis connection pool initialized")
    except Exception as exc:
        logger.warning("Redis offline (running in memory/fallback mode)", error=str(exc))
    try:
        yield
    finally:
        logger.info("Application shutting down...")
        await close_db_pool()
        await close_redis()
        logger.info("All connections cleanly closed")


def create_app() -> FastAPI:
    """Build and configure the FastAPI application."""
    app = FastAPI(
        title="CodeCelix Lead Finder API",
        version="0.1.0",
        description="Backend API for discovering and qualifying leads with WhatsApp and chatbot detection.",
        lifespan=lifespan,
    )

    # CORS configuration
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Register error handlers
    app.add_exception_handler(AppError, app_error_handler)

    # Health check endpoint
    @app.get("/health", tags=["Health"])
    async def health_check():
        db_ok = await check_db_health()
        return {
            "status": "ok" if db_ok else "degraded",
            "database": "connected" if db_ok else "disconnected",
            "environment": settings.ENVIRONMENT,
        }

    # Mount domain routers
    app.include_router(auth_router)
    app.include_router(admin_router)
    app.include_router(market_router)
    app.include_router(market_admin_router)

    # Mount Search Job router (Mervat)
    try:
        from app.modules.search.router import router as search_router
        if search_router is not None:
            app.include_router(search_router)
    except (ImportError, AttributeError):
        pass

    # Mount Results router (Mervat)
    try:
        from app.modules.results.router import router as results_router
        if results_router is not None:
            app.include_router(results_router)
    except (ImportError, AttributeError):
        pass

    # Mount Search Admin router (Mervat)
    try:
        from app.modules.search.admin_router import router as search_admin_router
        if search_admin_router is not None:
            app.include_router(search_admin_router)
    except (ImportError, AttributeError):
        pass

    # Mount Inspection Admin router (Hammad)
    try:
        from app.modules.inspection.admin_router import router as inspection_admin_router
        if inspection_admin_router is not None:
            app.include_router(inspection_admin_router)
    except (ImportError, AttributeError):
        pass

    # Local dev evidence serving endpoint (screenshots and HTML snapshots)
    @app.get("/v1/evidence/{file_name}", tags=["Evidence"])
    async def get_local_evidence(
        file_name: str,
        _user: dict = Depends(get_current_user),
    ):
        path = get_local_evidence_path(file_name)
        if path is None:
            raise HTTPException(status_code=404, detail="Evidence file not found")
        media_type = "text/html; charset=utf-8" if path.suffix == ".html" else "image/png"
        return FileResponse(path, media_type=media_type)

    return app


app = create_app()

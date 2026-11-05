"""FastAPI router for user authentication and session management.

Routes: /v1/auth/*
OWNER: Muhammad Ali (Database & Auth)
"""

import asyncpg
from fastapi import APIRouter, Depends, status
from app.core.deps import get_db, get_current_user
from app.modules.identity import service
from app.modules.identity.schemas import (
    RegisterRequest,
    LoginRequest,
    RefreshRequest,
    TokenResponse,
    UserResponse,
)

router = APIRouter(prefix="/v1/auth", tags=["Authentication"])


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register(req: RegisterRequest, conn: asyncpg.Connection = Depends(get_db)):
    return await service.register_user(
        conn=conn,
        email=req.email,
        password=req.password,
        full_name=req.full_name,
    )


@router.post("/login")
async def login(req: LoginRequest, conn: asyncpg.Connection = Depends(get_db)):
    tokens, user = await service.login_user(
        conn=conn,
        email=req.email,
        password=req.password,
    )
    return {
        "tokens": tokens,
        "user": user,
    }


@router.post("/refresh", response_model=TokenResponse)
async def refresh(req: RefreshRequest, conn: asyncpg.Connection = Depends(get_db)):
    return await service.refresh_session(conn=conn, raw_refresh_token=req.refresh_token)


@router.post("/logout")
async def logout(req: RefreshRequest, conn: asyncpg.Connection = Depends(get_db)):
    await service.logout_session(conn=conn, raw_refresh_token=req.refresh_token)
    return {"status": "ok"}


@router.post("/logout-all")
async def logout_all(
    current_user: dict = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_db),
):
    await service.logout_all_sessions(conn=conn, user_id=str(current_user["id"]))
    return {"status": "ok", "message": "All sessions terminated"}


@router.get("/me", response_model=UserResponse)
async def me(current_user: dict = Depends(get_current_user)):
    return UserResponse(
        id=current_user["id"],
        email=current_user["email"],
        full_name=current_user["full_name"],
        role=current_user["role"],
        is_active=current_user["is_active"],
        daily_lead_cap=current_user["daily_lead_cap"],
        created_at=current_user.get("created_at") or current_user.get("last_login_at"),
    )

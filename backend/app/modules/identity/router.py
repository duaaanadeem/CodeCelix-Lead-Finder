"""FastAPI router for user authentication and session management.

Supports both Authorization Bearer headers and HttpOnly cookies.
Routes: /v1/auth/*
OWNER: Muhammad Ali (Database & Auth)
"""

import asyncpg
from fastapi import APIRouter, Depends, Response, Cookie, status
from app.core.config import settings
from app.core.deps import get_db, get_current_user
from app.core.errors import UnauthorizedError
from app.modules.identity import service
from app.modules.identity.schemas import (
    RegisterRequest,
    LoginRequest,
    RefreshRequest,
    TokenResponse,
    UserResponse,
)

router = APIRouter(prefix="/v1/auth", tags=["Authentication"])


def _set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    """Helper to set secure HttpOnly cookies for access and refresh tokens."""
    is_prod = settings.ENVIRONMENT == "production"

    # Access token cookie (valid across entire API)
    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,
        max_age=settings.AUTH_TOKEN_LIFE,
        expires=settings.AUTH_TOKEN_LIFE,
        samesite="lax",
        secure=is_prod,
        path="/",
    )

    # Refresh token cookie
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        max_age=settings.REFRESH_TOKEN_LIFE,
        expires=settings.REFRESH_TOKEN_LIFE,
        samesite="lax",
        secure=is_prod,
        path="/v1/auth",
    )


def _clear_auth_cookies(response: Response) -> None:
    """Helper to clear auth cookies on logout."""
    response.delete_cookie(key="access_token", path="/")
    response.delete_cookie(key="refresh_token", path="/v1/auth")


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register(req: RegisterRequest, conn: asyncpg.Connection = Depends(get_db)):
    return await service.register_user(
        conn=conn,
        email=req.email,
        password=req.password,
        full_name=req.full_name,
    )


@router.post("/login")
async def login(
    req: LoginRequest,
    response: Response,
    conn: asyncpg.Connection = Depends(get_db),
):
    tokens, user = await service.login_user(
        conn=conn,
        email=req.email,
        password=req.password,
    )

    # Set HttpOnly cookies
    _set_auth_cookies(
        response=response,
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token,
    )

    return {
        "tokens": tokens,
        "user": user,
    }


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    response: Response,
    req: RefreshRequest | None = None,
    refresh_token_cookie: str | None = Cookie(default=None, alias="refresh_token"),
    conn: asyncpg.Connection = Depends(get_db),
):
    # Retrieve token from request body or fallback to HttpOnly cookie
    raw_token = (req.refresh_token if req and req.refresh_token else None) or refresh_token_cookie
    if not raw_token:
        raise UnauthorizedError("Missing refresh token in request body or cookie")

    new_tokens = await service.refresh_session(conn=conn, raw_refresh_token=raw_token)

    # Set rotated cookies
    _set_auth_cookies(
        response=response,
        access_token=new_tokens.access_token,
        refresh_token=new_tokens.refresh_token,
    )

    return new_tokens


@router.post("/logout")
async def logout(
    response: Response,
    req: RefreshRequest | None = None,
    refresh_token_cookie: str | None = Cookie(default=None, alias="refresh_token"),
    conn: asyncpg.Connection = Depends(get_db),
):
    raw_token = (req.refresh_token if req and req.refresh_token else None) or refresh_token_cookie
    if raw_token:
        await service.logout_session(conn=conn, raw_refresh_token=raw_token)

    _clear_auth_cookies(response)
    return {"status": "ok"}


@router.post("/logout-all")
async def logout_all(
    response: Response,
    current_user: dict = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_db),
):
    await service.logout_all_sessions(conn=conn, user_id=str(current_user["id"]))
    _clear_auth_cookies(response)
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
        created_at=current_user["created_at"],
    )

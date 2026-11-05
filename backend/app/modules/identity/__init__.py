"""PUBLIC API for identity, authentication, and access module.

OWNER: Muhammad Ali (Database & Auth)
"""

from app.modules.identity.router import router as auth_router
from app.modules.identity.admin_router import admin_router
from app.modules.identity.schemas import (
    RegisterRequest,
    LoginRequest,
    RefreshRequest,
    TokenResponse,
    UserResponse,
)
from app.modules.identity.service import (
    register_user,
    login_user,
    refresh_session,
    logout_session,
    logout_all_sessions,
)
from app.modules.identity.quota import check_user_quota

__all__ = [
    "auth_router",
    "admin_router",
    "RegisterRequest",
    "LoginRequest",
    "RefreshRequest",
    "TokenResponse",
    "UserResponse",
    "register_user",
    "login_user",
    "refresh_session",
    "logout_session",
    "logout_all_sessions",
    "check_user_quota",
]

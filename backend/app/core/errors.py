"""Application error hierarchy and error catalogue.

Standardizes all error responses as {"code": str, "message": str, "details": any}.
OWNER: Muhammad Ali (Database & Auth)
"""

from typing import Any
from fastapi import Request, status
from fastapi.responses import JSONResponse


class AppError(Exception):
    """Base application exception with error code and HTTP status code."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        details: Any = None,
    ):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details


# Authentication & Access Errors
class InvalidCredentialsError(AppError):
    def __init__(self, message: str = "Invalid email or password"):
        super().__init__("INVALID_CREDENTIALS", message, status.HTTP_401_UNAUTHORIZED)


class AccountLockedError(AppError):
    def __init__(self, message: str = "Account is temporarily locked due to too many failed attempts"):
        super().__init__("ACCOUNT_LOCKED", message, status.HTTP_403_FORBIDDEN)


class UnauthorizedError(AppError):
    def __init__(self, message: str = "Authentication required"):
        super().__init__("UNAUTHORIZED", message, status.HTTP_401_UNAUTHORIZED)


class ForbiddenError(AppError):
    def __init__(self, message: str = "Insufficient permissions"):
        super().__init__("FORBIDDEN", message, status.HTTP_403_FORBIDDEN)


class TokenExpiredError(AppError):
    def __init__(self, message: str = "Token has expired"):
        super().__init__("TOKEN_EXPIRED", message, status.HTTP_401_UNAUTHORIZED)


class TokenRevokedError(AppError):
    def __init__(self, message: str = "Token has been revoked"):
        super().__init__("TOKEN_REVOKED", message, status.HTTP_401_UNAUTHORIZED)


class TokenReuseDetectedError(AppError):
    def __init__(self, message: str = "Token reuse detected. All tokens in this family have been revoked"):
        super().__init__("TOKEN_REUSE_DETECTED", message, status.HTTP_401_UNAUTHORIZED)


class QuotaExceededError(AppError):
    def __init__(self, message: str = "Daily lead quota exceeded"):
        super().__init__("DAILY_QUOTA_EXCEEDED", message, status.HTTP_429_TOO_MANY_REQUESTS)


class NotFoundError(AppError):
    def __init__(self, message: str = "Resource not found", code: str = "NOT_FOUND"):
        super().__init__(code, message, status.HTTP_404_NOT_FOUND)


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    """Global handler for all custom AppError exceptions."""
    payload = {
        "code": exc.code,
        "message": exc.message,
    }
    if exc.details is not None:
        payload["details"] = exc.details
    return JSONResponse(status_code=exc.status_code, content=payload)

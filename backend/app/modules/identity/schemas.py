"""Pydantic schemas for identity, authentication, and user access.

OWNER: Muhammad Ali (Database & Auth)
"""

from datetime import datetime
from typing import Literal
import uuid
from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str | None = Field(default=None, max_length=100)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str | None = None


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "Bearer"
    expires_in: int


class UserResponse(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str | None
    role: Literal["admin", "user"]
    is_active: bool
    email_verified: bool = False
    daily_lead_cap: int | None
    created_at: datetime


class UpdateUserCapRequest(BaseModel):
    daily_lead_cap: int | None = Field(ge=0, default=None)


class LimitUpdateRequest(BaseModel):
    limits: dict[str, str]


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ForgotPasswordResponse(BaseModel):
    message: str
    reset_token: str | None = None


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)
    new_password: str = Field(min_length=8, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)


class ResendVerificationRequest(BaseModel):
    email: EmailStr


class StatusMessageResponse(BaseModel):
    status: str = "ok"
    message: str

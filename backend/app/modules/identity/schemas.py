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
    daily_lead_cap: int | None
    created_at: datetime


class UpdateUserCapRequest(BaseModel):
    daily_lead_cap: int | None = Field(ge=0, default=None)


class LimitUpdateRequest(BaseModel):
    limits: dict[str, str]

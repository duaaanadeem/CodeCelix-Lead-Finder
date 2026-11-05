"""Unit tests for identity module and core security utilities.

OWNER: Muhammad Ali (Database & Auth)
"""

import pytest
from app.core.security import (
    hash_password,
    verify_password,
    hash_token,
    create_access_token,
    create_refresh_token,
    decode_access_token,
    decode_refresh_token,
)
from app.core.phone import normalize_e164, is_mobile


def test_password_hashing():
    pw = "SuperSecurePassword2026!"
    hashed = hash_password(pw)
    assert hashed != pw
    assert verify_password(pw, hashed) is True
    assert verify_password("WrongPassword", hashed) is False


def test_token_hashing():
    token = "some-refresh-token-string"
    h1 = hash_token(token)
    h2 = hash_token(token)
    assert h1 == h2
    assert len(h1) == 64  # SHA-256 hex


def test_access_token_creation_and_decoding():
    token, exp = create_access_token(
        user_id="11111111-1111-1111-1111-111111111111",
        email="test@example.com",
        role="user",
        token_version=0,
    )
    payload = decode_access_token(token)
    assert payload["sub"] == "11111111-1111-1111-1111-111111111111"
    assert payload["email"] == "test@example.com"
    assert payload["role"] == "user"
    assert payload["type"] == "access"


def test_refresh_token_creation_and_decoding():
    token, token_id, family_id, exp = create_refresh_token(
        user_id="11111111-1111-1111-1111-111111111111",
    )
    payload = decode_refresh_token(token)
    assert payload["sub"] == "11111111-1111-1111-1111-111111111111"
    assert payload["jti"] == token_id
    assert payload["family_id"] == family_id
    assert payload["type"] == "refresh"


def test_phone_normalization_and_mobile_check():
    # UAE numbers
    assert normalize_e164("050 123 4567", country_hint="AE") == "+971501234567"
    assert is_mobile("+971501234567", country_hint="AE") is True
    # UK numbers
    assert normalize_e164("07123 456789", country_hint="GB") == "+447123456789"
    # Invalid numbers
    assert normalize_e164("invalid", country_hint="AE") is None
    assert is_mobile("invalid", country_hint="AE") is False

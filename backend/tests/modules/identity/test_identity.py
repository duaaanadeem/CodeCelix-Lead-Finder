"""Unit tests for identity module and core security utilities.

OWNER: Muhammad Ali (Database & Auth)
"""

import pytest
import httpx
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
from app.main import app
from app.core.db import init_db_pool, close_db_pool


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


@pytest.mark.asyncio
async def test_cookie_authentication_flow():
    await init_db_pool()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            # 1. Login with user created earlier
            login_res = await client.post("/v1/auth/login", json={
                "email": "ali@codecelix.com",
                "password": "SuperPassword123!",
            })
            assert login_res.status_code == 200
            # Check Set-Cookie headers
            cookies = login_res.cookies
            assert "access_token" in cookies
            assert "refresh_token" in cookies

            # 2. Access /v1/auth/me using ONLY cookies (NO Authorization header)
            me_res = await client.get("/v1/auth/me")
            assert me_res.status_code == 200
            assert me_res.json()["email"] == "ali@codecelix.com"

            # 3. Refresh using ONLY the cookie
            ref_res = await client.post("/v1/auth/refresh")
            assert ref_res.status_code == 200
            assert "access_token" in ref_res.cookies
            assert "refresh_token" in ref_res.cookies

            # 4. Logout clears cookies
            logout_res = await client.post("/v1/auth/logout")
            assert logout_res.status_code == 200
    finally:
        await close_db_pool()


@pytest.mark.asyncio
async def test_refresh_cookie_path_works_behind_api_proxy():
    await init_db_pool()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            login_res = await client.post("/v1/auth/login", json={
                "email": "ali@codecelix.com",
                "password": "SuperPassword123!",
            })
            assert login_res.status_code == 200
            set_cookie_headers = login_res.headers.get_list("set-cookie")
            refresh_headers = [h for h in set_cookie_headers if h.startswith("refresh_token=")]
            assert len(refresh_headers) == 1
            assert "Path=/" in refresh_headers[0]
            assert "Path=/v1/auth" not in refresh_headers[0]
    finally:
        await close_db_pool()


@pytest.mark.asyncio
async def test_password_reset_and_change_flow():
    import uuid
    from app.core.db import get_db_pool

    email = f"reset-{uuid.uuid4().hex[:8]}@codecelix.com"
    initial_pw = "InitialPass123!"
    reset_pw = "ResetPass456!"
    final_pw = "FinalPass789!"

    await init_db_pool()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            reg = await client.post("/v1/auth/register", json={
                "email": email,
                "password": initial_pw,
                "full_name": "Reset Tester",
            })
            assert reg.status_code == 201

            forgot = await client.post("/v1/auth/forgot-password", json={"email": email})
            assert forgot.status_code == 200
            token = forgot.json()["reset_token"]
            assert token and len(token) >= 16

            # Unknown email returns same generic message without token
            unknown = await client.post("/v1/auth/forgot-password", json={"email": "missing@codecelix.com"})
            assert unknown.status_code == 200
            assert unknown.json()["reset_token"] is None

            reset = await client.post("/v1/auth/reset-password", json={
                "token": token,
                "new_password": reset_pw,
            })
            assert reset.status_code == 200

            # Reusing the same reset token must fail
            reused = await client.post("/v1/auth/reset-password", json={
                "token": token,
                "new_password": final_pw,
            })
            assert reused.status_code == 400

            # Old password rejected, new password succeeds
            bad_login = await client.post("/v1/auth/login", json={"email": email, "password": initial_pw})
            assert bad_login.status_code == 401

            good_login = await client.post("/v1/auth/login", json={"email": email, "password": reset_pw})
            assert good_login.status_code == 200
            old_access = good_login.json()["tokens"]["access_token"]
            old_refresh = good_login.json()["tokens"]["refresh_token"]

            # Wrong current password on change-password must fail with 401 INVALID_CREDENTIALS
            wrong_change = await client.post("/v1/auth/change-password", json={
                "current_password": "WrongPassword123!",
                "new_password": final_pw,
            })
            assert wrong_change.status_code == 401
            assert wrong_change.json()["code"] == "INVALID_CREDENTIALS"

            # Authenticated user can change password cleanly
            changed = await client.post("/v1/auth/change-password", json={
                "current_password": reset_pw,
                "new_password": final_pw,
            })
            assert changed.status_code == 200

            # Old access and refresh tokens from before change-password must be revoked
            revoked_me = await client.get(
                "/v1/auth/me",
                headers={"Authorization": f"Bearer {old_access}"},
            )
            assert revoked_me.status_code == 401

            revoked_refresh = await client.post(
                "/v1/auth/refresh",
                json={"refresh_token": old_refresh},
            )
            assert revoked_refresh.status_code == 401

            # New rotated cookies issued by change-password must work for /me and /refresh
            me_res = await client.get("/v1/auth/me")
            assert me_res.status_code == 200
            assert me_res.json()["email"] == email

            new_refresh_res = await client.post("/v1/auth/refresh")
            assert new_refresh_res.status_code == 200

            # Expired reset token must be rejected
            expired_forgot = await client.post("/v1/auth/forgot-password", json={"email": email})
            assert expired_forgot.status_code == 200
            expired_tok = expired_forgot.json()["reset_token"]
            async with get_db_pool().acquire() as conn:
                await conn.execute(
                    """
                    update user_action_tokens
                    set expires_at = now() - interval '1 minute'
                    where user_id = (select id from users where email = $1)
                      and purpose = 'PASSWORD_RESET'
                    """,
                    email,
                )
            expired_reset = await client.post("/v1/auth/reset-password", json={
                "token": expired_tok,
                "new_password": initial_pw,
            })
            assert expired_reset.status_code == 400
    finally:
        async with get_db_pool().acquire() as conn:
            await conn.execute("delete from users where email = $1", email)
        await close_db_pool()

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
    import uuid
    from app.core.db import get_db_pool

    email = f"cookie-{uuid.uuid4().hex[:8]}@codecelix.com"
    password = "SuperPassword123!"

    await init_db_pool()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            reg_res = await client.post("/v1/auth/register", json={
                "email": email,
                "password": password,
                "full_name": "Cookie Tester",
            })
            assert reg_res.status_code == 201
            assert reg_res.json()["daily_lead_cap"] == 500
            client.cookies.clear()

            # 1. Login with newly registered user
            login_res = await client.post("/v1/auth/login", json={
                "email": email,
                "password": password,
            })
            assert login_res.status_code == 200
            # Check Set-Cookie headers
            cookies = login_res.cookies
            assert "access_token" in cookies
            assert "refresh_token" in cookies

            # 2. Access /v1/auth/me using ONLY cookies (NO Authorization header)
            me_res = await client.get("/v1/auth/me")
            assert me_res.status_code == 200
            assert me_res.json()["email"] == email

            # 3. Refresh using ONLY the cookie
            ref_res = await client.post("/v1/auth/refresh")
            assert ref_res.status_code == 200
            assert "access_token" in ref_res.cookies
            assert "refresh_token" in ref_res.cookies

            # 4. Logout clears cookies
            logout_res = await client.post("/v1/auth/logout")
            assert logout_res.status_code == 200
    finally:
        async with get_db_pool().acquire() as conn:
            await conn.execute("delete from users where email = $1", email)
        await close_db_pool()


@pytest.mark.asyncio
async def test_refresh_cookie_path_works_behind_api_proxy():
    import uuid
    from app.core.db import get_db_pool

    email = f"cookie-path-{uuid.uuid4().hex[:8]}@codecelix.com"
    password = "SuperPassword123!"

    await init_db_pool()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            reg_res = await client.post("/v1/auth/register", json={
                "email": email,
                "password": password,
                "full_name": "Cookie Path Tester",
            })
            assert reg_res.status_code == 201
            assert reg_res.json()["daily_lead_cap"] == 500
            client.cookies.clear()

            login_res = await client.post("/v1/auth/login", json={
                "email": email,
                "password": password,
            })
            assert login_res.status_code == 200
            set_cookie_headers = login_res.headers.get_list("set-cookie")
            refresh_headers = [h for h in set_cookie_headers if h.startswith("refresh_token=")]
            assert len(refresh_headers) == 1
            assert "Path=/" in refresh_headers[0]
            assert "Path=/v1/auth" not in refresh_headers[0]
    finally:
        async with get_db_pool().acquire() as conn:
            await conn.execute("delete from users where email = $1", email)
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


@pytest.mark.asyncio
async def test_quota_audit_usage_storage_and_admin_mounts():
    import uuid
    from pathlib import Path
    from app.core.audit import write_audit
    from app.core.db import get_db_pool
    from app.core.errors import QuotaExceededError
    from app.core.limits import invalidate_limits_cache
    from app.core.storage import get_local_evidence_path, upload_evidence
    from app.core.usage import record_usage
    from app.modules.identity.quota import check_user_quota

    openapi_paths = set(app.openapi()["paths"].keys())
    assert "/v1/admin/costs" in openapi_paths
    assert "/v1/admin/chatbot-signatures" in openapi_paths
    assert "/v1/evidence/{file_name}" in openapi_paths

    email = f"quota-admin-{uuid.uuid4().hex[:8]}@codecelix.com"
    regular_email = f"quota-user-{uuid.uuid4().hex[:8]}@codecelix.com"
    created_file: Path | None = None
    user_id: str | None = None
    regular_user_id: str | None = None

    await init_db_pool()
    try:
        async with get_db_pool().acquire() as conn:
            row = await conn.fetchrow(
                """
                insert into users (email, password_hash, full_name, role, daily_lead_cap)
                values ($1, $2, 'Quota Admin', 'admin', null)
                returning id::text
                """,
                email,
                hash_password("QuotaPass123!"),
            )
            user_id = row["id"]

            # Admins are unlimited regardless of requested lead count
            assert await check_user_quota(conn, user_id, 5000) >= 5000

            reg_row = await conn.fetchrow(
                """
                insert into users (email, password_hash, full_name, role, daily_lead_cap)
                values ($1, $2, 'Quota Regular User', 'user', 30)
                returning id::text
                """,
                regular_email,
                hash_password("QuotaPass123!"),
            )
            regular_user_id = reg_row["id"]

            # 1. Quota check enforces per-user daily cap on non-admin users
            assert await check_user_quota(conn, regular_user_id, 20) == 30

            # Insert an active QUEUED job consuming 20 of 30 leads today
            await conn.execute(
                """
                insert into search_jobs (user_id, country, niche, lead_count, status)
                values ($1, 'AE', 'REAL_ESTATE', 20, 'QUEUED')
                """,
                regular_user_id,
            )
            assert await check_user_quota(conn, regular_user_id, 10) == 10
            with pytest.raises(QuotaExceededError):
                await check_user_quota(conn, regular_user_id, 11)

            # 2. write_audit & record_usage write cleanly to audit_log & provider_usage
            await write_audit(
                conn,
                actor_user_id=user_id,
                action="TEST_ACTION",
                entity_type="users",
                entity_id=user_id,
                metadata={"source": "pytest"},
            )
            await record_usage(
                conn,
                job_id=None,
                provider="google_places",
                operation="text_search",
                units=1,
                cost_usd=0.032,
                metadata={"ignored": True},
            )
            audit_count = await conn.fetchval(
                "select count(*) from audit_log where actor_user_id = $1 and action = 'TEST_ACTION'",
                user_id,
            )
            assert audit_count == 1
            usage_id = await conn.fetchval(
                "select id from provider_usage where provider = 'google_places' and job_id is null order by id desc limit 1"
            )
            assert usage_id is not None

        # 3. Admin PUT /v1/admin/limits works end-to-end with JSONB & write_audit
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            login_res = await client.post("/v1/auth/login", json={
                "email": email,
                "password": "QuotaPass123!",
            })
            assert login_res.status_code == 200

            limit_res = await client.put("/v1/admin/limits", json={
                "limits": {"test_temp_limit": "42"}
            })
            assert limit_res.status_code == 200
            assert limit_res.json()["limits"]["test_temp_limit"] == "42"

            # 4. Local evidence upload persists bytes & serves them behind auth
            uri = await upload_evidence(b"fake-png-bytes", "image/png", "png")
            assert uri.startswith("/api/v1/evidence/")
            file_name = uri.rsplit("/", 1)[-1]
            created_file = get_local_evidence_path(file_name)
            assert created_file is not None and created_file.read_bytes() == b"fake-png-bytes"

            serve_res = await client.get(f"/v1/evidence/{file_name}")
            assert serve_res.status_code == 200
            assert serve_res.content == b"fake-png-bytes"

            traversal_res = await client.get("/v1/evidence/..%2F..%2F.env")
            assert traversal_res.status_code == 404
    finally:
        if created_file and created_file.exists():
            created_file.unlink()
        async with get_db_pool().acquire() as conn:
            if regular_user_id:
                await conn.execute("delete from search_jobs where user_id = $1", regular_user_id)
                await conn.execute("delete from users where id = $1", regular_user_id)
            if user_id:
                await conn.execute("delete from search_jobs where user_id = $1", user_id)
                await conn.execute("delete from audit_log where actor_user_id = $1", user_id)
                await conn.execute("delete from users where id = $1", user_id)
            await conn.execute("delete from app_limits where key = 'test_temp_limit'")
            await conn.execute(
                "delete from provider_usage where provider = 'google_places' and job_id is null"
            )
        invalidate_limits_cache()
        await close_db_pool()


@pytest.mark.asyncio
async def test_email_verification_register_block_verify_and_login_flow(monkeypatch: pytest.MonkeyPatch):
    import uuid
    from app.core.config import settings
    from app.core.db import get_db_pool
    from app.modules.identity import service as identity_service

    sent_tokens: list[tuple[str, str]] = []

    async def fake_send_verification(to_email: str, full_name: str | None, raw_token: str) -> None:
        del full_name
        sent_tokens.append((to_email, raw_token))

    monkeypatch.setattr(settings, "REQUIRE_EMAIL_VERIFICATION", True)
    monkeypatch.setattr(settings, "SMTP_USERNAME", "mailer@gmail.com")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "test-app-pass")
    monkeypatch.setattr(identity_service, "send_verification_email", fake_send_verification)

    email = f"verify-{uuid.uuid4().hex[:8]}@codecelix.com"
    password = "VerifyPass123!"

    await init_db_pool()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            reg_res = await client.post("/v1/auth/register", json={
                "email": email,
                "password": password,
                "full_name": "Verify Tester",
            })
            assert reg_res.status_code == 201
            assert reg_res.json()["email_verified"] is False
            assert len(sent_tokens) == 1
            first_token = sent_tokens[0][1]

            blocked_login = await client.post("/v1/auth/login", json={
                "email": email,
                "password": password,
            })
            assert blocked_login.status_code == 403
            assert blocked_login.json()["code"] == "EMAIL_NOT_VERIFIED"

            resend_res = await client.post("/v1/auth/resend-verification", json={"email": email})
            assert resend_res.status_code == 200
            assert len(sent_tokens) == 2
            second_token = sent_tokens[1][1]
            assert second_token != first_token

            stale_verify = await client.post("/v1/auth/verify-email", json={"token": first_token})
            assert stale_verify.status_code == 400
            assert stale_verify.json()["code"] == "INVALID_VERIFICATION_TOKEN"

            ok_verify = await client.post("/v1/auth/verify-email", json={"token": second_token})
            assert ok_verify.status_code == 200

            reused_verify = await client.post("/v1/auth/verify-email", json={"token": second_token})
            assert reused_verify.status_code == 400

            good_login = await client.post("/v1/auth/login", json={
                "email": email,
                "password": password,
            })
            assert good_login.status_code == 200
            assert good_login.json()["user"]["email_verified"] is True
            assert "access_token" in good_login.cookies
    finally:
        async with get_db_pool().acquire() as conn:
            await conn.execute("delete from users where email = $1", email)
        await close_db_pool()

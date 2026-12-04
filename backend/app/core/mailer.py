"""SMTP email delivery helpers for verification and password resets."""

from __future__ import annotations

import asyncio
import html
import smtplib
import ssl
from email.message import EmailMessage
from urllib.parse import quote

from app.core.config import settings


def is_smtp_configured() -> bool:
    """Return True when SMTP host, username, and password are all configured."""
    return bool(
        (settings.SMTP_HOST or "").strip()
        and (settings.SMTP_USERNAME or "").strip()
        and (settings.SMTP_PASSWORD or "").strip()
    )


def _send_email_sync(
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str,
) -> None:
    username = (settings.SMTP_USERNAME or "").strip()
    password = (settings.SMTP_PASSWORD or "").replace(" ", "").strip()
    from_email = (settings.SMTP_FROM_EMAIL or username).strip()
    from_name = (settings.SMTP_FROM_NAME or "CodeCelix Lead Finder").strip()

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"{from_name} <{from_email}>"
    msg["To"] = to_email
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    ssl_context = ssl.create_default_context()
    if settings.SMTP_PORT == 465:
        with smtplib.SMTP_SSL(
            settings.SMTP_HOST,
            settings.SMTP_PORT,
            timeout=15,
            context=ssl_context,
        ) as server:
            server.login(username, password)
            server.send_message(msg)
        return

    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as server:
        server.ehlo()
        if settings.SMTP_USE_TLS:
            server.starttls(context=ssl_context)
            server.ehlo()
        server.login(username, password)
        server.send_message(msg)


async def send_email(
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str,
) -> None:
    """Send an email asynchronously off the main event loop."""
    if not is_smtp_configured():
        raise RuntimeError("SMTP credentials are not configured.")
    await asyncio.to_thread(_send_email_sync, to_email, subject, text_body, html_body)


async def send_verification_email(
    to_email: str,
    full_name: str | None,
    raw_token: str,
) -> None:
    """Send a 24-hour account verification link to a newly registered user."""
    base_url = settings.APP_BASE_URL.rstrip("/")
    verify_url = f"{base_url}/verify-email?token={quote(raw_token, safe='')}"
    greeting = f"Hi {full_name.strip()}," if full_name and full_name.strip() else "Hi,"
    safe_greeting = html.escape(greeting)
    safe_url = html.escape(verify_url, quote=True)
    safe_token = html.escape(raw_token)

    subject = "Verify your email — CodeCelix Lead Finder"
    text_body = (
        f"{greeting}\n\n"
        "Please verify your email address to activate your CodeCelix Lead Finder account.\n\n"
        f"Verification link (expires in 24 hours):\n{verify_url}\n\n"
        f"Verification token:\n{raw_token}\n\n"
        "If you did not create this account, you can safely ignore this email.\n"
    )
    html_body = (
        "<div style=\"font-family:Arial,sans-serif;max-width:560px;margin:0 auto;color:#0f172a;\">"
        f"<p>{safe_greeting}</p>"
        "<p>Please verify your email address to activate your <strong>CodeCelix Lead Finder</strong> account.</p>"
        f"<p style=\"margin:24px 0;\"><a href=\"{safe_url}\" "
        "style=\"background:#2563eb;color:#ffffff;padding:12px 20px;border-radius:8px;"
        "text-decoration:none;font-weight:600;display:inline-block;\">Verify Email Address</a></p>"
        "<p style=\"font-size:13px;color:#475569;\">This link expires in 24 hours. If the button doesn't work, "
        f"open:<br><span style=\"word-break:break-all;\">{safe_url}</span></p>"
        f"<p style=\"font-size:12px;color:#64748b;\">Token: <code>{safe_token}</code></p>"
        "</div>"
    )
    await send_email(to_email, subject, text_body, html_body)


async def send_password_reset_email(
    to_email: str,
    full_name: str | None,
    raw_token: str,
) -> None:
    """Send a 30-minute password reset link to the user's verified email."""
    base_url = settings.APP_BASE_URL.rstrip("/")
    reset_url = f"{base_url}/reset-password?token={quote(raw_token, safe='')}"
    greeting = f"Hi {full_name.strip()}," if full_name and full_name.strip() else "Hi,"
    safe_greeting = html.escape(greeting)
    safe_url = html.escape(reset_url, quote=True)
    safe_token = html.escape(raw_token)

    subject = "Reset your password — CodeCelix Lead Finder"
    text_body = (
        f"{greeting}\n\n"
        "A password reset was requested for your CodeCelix Lead Finder account.\n\n"
        f"Reset link (expires in 30 minutes):\n{reset_url}\n\n"
        f"Reset token:\n{raw_token}\n\n"
        "If you did not request this, you can safely ignore this email.\n"
    )
    html_body = (
        "<div style=\"font-family:Arial,sans-serif;max-width:560px;margin:0 auto;color:#0f172a;\">"
        f"<p>{safe_greeting}</p>"
        "<p>A password reset was requested for your <strong>CodeCelix Lead Finder</strong> account.</p>"
        f"<p style=\"margin:24px 0;\"><a href=\"{safe_url}\" "
        "style=\"background:#0f172a;color:#ffffff;padding:12px 20px;border-radius:8px;"
        "text-decoration:none;font-weight:600;display:inline-block;\">Reset Password</a></p>"
        "<p style=\"font-size:13px;color:#475569;\">This link expires in 30 minutes. If the button doesn't work, "
        f"open:<br><span style=\"word-break:break-all;\">{safe_url}</span></p>"
        f"<p style=\"font-size:12px;color:#64748b;\">Token: <code>{safe_token}</code></p>"
        "</div>"
    )
    await send_email(to_email, subject, text_body, html_body)

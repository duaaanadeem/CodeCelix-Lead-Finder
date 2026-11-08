"""Persist inspection evidence through the shared storage helper."""

from app.core.storage import upload_evidence


async def save_html_snapshot(html: str) -> str:
    return await upload_evidence(html.encode("utf-8"), "text/html", "html")


async def save_screenshot(content: bytes) -> str:
    return await upload_evidence(content, "image/png", "png")

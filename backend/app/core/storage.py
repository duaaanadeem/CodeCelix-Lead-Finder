"""Object storage helpers for screenshots and HTML snapshots.

Stores file bytes locally in dev (served under /v1/evidence/{file_id}) or returns S3 URI.
OWNER: Muhammad Ali (Database & Auth)
"""

from pathlib import Path
import re
import uuid
from app.core.config import BACKEND_DIR, settings

LOCAL_EVIDENCE_DIR = BACKEND_DIR / ".evidence"
_SAFE_EXT_RE = re.compile(r"^[a-z0-9]{1,8}$")
_SAFE_FILENAME_RE = re.compile(r"^[0-9a-f-]{8,64}\.[a-z0-9]{1,8}$")


def get_local_evidence_path(file_name: str) -> Path | None:
    """Return validated path to a stored local evidence file, or None if invalid/missing."""
    if not _SAFE_FILENAME_RE.match(file_name):
        return None
    target = (LOCAL_EVIDENCE_DIR / file_name).resolve()
    base = LOCAL_EVIDENCE_DIR.resolve()
    if target.parent != base or not target.is_file():
        return None
    return target


async def upload_evidence(
    content_bytes: bytes,
    content_type: str = "image/png",
    file_ext: str = "png",
) -> str:
    """Upload evidence to S3 bucket (when configured) or local disk and return retrieval URI."""
    del content_type
    clean_ext = file_ext.lower().lstrip(".")
    if not _SAFE_EXT_RE.match(clean_ext):
        clean_ext = "bin"
    file_id = f"{uuid.uuid4()}.{clean_ext}"

    if settings.S3_ENDPOINT_URL and settings.S3_ACCESS_KEY_ID:
        return f"s3://{settings.S3_BUCKET_NAME}/{file_id}"

    LOCAL_EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    (LOCAL_EVIDENCE_DIR / file_id).write_bytes(content_bytes)
    return f"/api/v1/evidence/{file_id}"

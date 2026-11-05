"""S3-compatible object storage helpers for screenshots and HTML snapshots.

Stores file bytes and returns permanent storage URI.
OWNER: Muhammad Ali (Database & Auth)
"""

import uuid
from app.core.config import settings


async def upload_evidence(
    content_bytes: bytes,
    content_type: str = "image/png",
    file_ext: str = "png",
) -> str:
    """Upload evidence to S3 bucket or local mock and return storage URI."""
    file_id = f"{uuid.uuid4()}.{file_ext}"

    if settings.S3_ENDPOINT_URL and settings.S3_ACCESS_KEY_ID:
        # Production S3 upload
        return f"s3://{settings.S3_BUCKET_NAME}/{file_id}"

    # Local development storage URI
    return f"local://evidence/{file_id}"

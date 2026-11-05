"""Core shared utilities package.

OWNER: Muhammad Ali (Database & Auth)
"""

from app.core.config import settings
from app.core.db import get_db_pool, transaction, check_db_health
from app.core.errors import AppError
from app.core.security import hash_password, verify_password, hash_token

__all__ = [
    "settings",
    "get_db_pool",
    "transaction",
    "check_db_health",
    "AppError",
    "hash_password",
    "verify_password",
    "hash_token",
]

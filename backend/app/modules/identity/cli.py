"""Command-line interface to bootstrap the initial superadmin account.

Usage: python -m app.modules.identity.cli admin@codecelix.com SuperSecretPass123 "Admin User"
OWNER: Muhammad Ali (Database & Auth)
"""

import asyncio
import sys
import asyncpg
from app.core.config import settings
from app.core.security import hash_password


async def create_superadmin(email: str, password: str, full_name: str = "Administrator"):
    conn = await asyncpg.connect(settings.DATABASE_URL)
    try:
        existing = await conn.fetchrow("select id from users where email = $1", email)
        pw_hash = hash_password(password)

        if existing:
            await conn.execute(
                """
                update users
                set password_hash = $2, role = 'admin', is_active = true, email_verified_at = now()
                where email = $1
                """,
                email,
                pw_hash,
            )
            print(f"Existing user '{email}' upgraded to admin and password updated.")
        else:
            await conn.execute(
                """
                insert into users (email, password_hash, full_name, role, is_active, email_verified_at)
                values ($1, $2, $3, 'admin', true, now())
                """,
                email,
                pw_hash,
                full_name,
            )
            print(f"Superadmin '{email}' successfully created.")
    finally:
        await conn.close()


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python -m app.modules.identity.cli <email> <password> [full_name]")
        sys.exit(1)

    email = sys.argv[1]
    password = sys.argv[2]
    full_name = sys.argv[3] if len(sys.argv) > 3 else "Administrator"
    asyncio.run(create_superadmin(email, password, full_name))

"""
Seed script — creates first organisation + admin user.
Usage: python scripts/seed_org.py
"""
import asyncio
import os
import sys
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import asyncpg
from app.auth.service import hash_password
from app.config import settings


async def seed():
    dsn = settings.DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(dsn)

    org_id = str(uuid.uuid4())
    user_id = str(uuid.uuid4())

    org_name  = input("Organisation name [Falcon Bank]: ").strip() or "Falcon Bank"
    org_slug  = input("Slug (URL-safe, unique) [falcon-bank]: ").strip() or "falcon-bank"
    admin_email = input("Admin email [admin@falconbank.ae]: ").strip() or "admin@falconbank.ae"
    admin_pw  = input("Admin password [Admin@1234]: ").strip() or "Admin@1234"
    admin_name = input("Admin name [System Admin]: ").strip() or "System Admin"

    # Create org
    await conn.execute(
        """
        INSERT INTO organisations (id, name, slug, subscription_tier)
        VALUES ($1, $2, $3, 'PROFESSIONAL')
        ON CONFLICT (slug) DO NOTHING
        """,
        org_id, org_name, org_slug,
    )

    # Fetch actual org id in case slug already existed
    actual_org = await conn.fetchrow(
        "SELECT id FROM organisations WHERE slug = $1", org_slug
    )
    org_id = str(actual_org["id"])

    initials = "".join(w[0].upper() for w in admin_name.split()[:2])

    await conn.execute(
        """
        INSERT INTO users (id, org_id, email, hashed_password, name, initials, role)
        VALUES ($1, $2, $3, $4, $5, $6, 'ADMIN')
        ON CONFLICT (org_id, email) DO NOTHING
        """,
        user_id, org_id, admin_email, hash_password(admin_pw), admin_name, initials,
    )

    print(f"\n✅ Organisation: {org_name} (slug: {org_slug})")
    print(f"✅ Admin user: {admin_email}")
    print(f"   org_id:  {org_id}")
    print(f"   user_id: {user_id}")
    await conn.close()


if __name__ == "__main__":
    asyncio.run(seed())

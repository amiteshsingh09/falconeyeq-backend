import asyncio
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import asyncpg
import bcrypt
from app.config import settings


async def fix():
    dsn = settings.DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(dsn)

    email = "admin@finsecure.com"
    password = "Admin@1234"

    h = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

    result = await conn.execute(
        "UPDATE users SET hashed_password = $1 WHERE email = $2",
        h, email,
    )
    print(f"Updated: {result}")
    print(f"Password for {email} set to: {password}")
    await conn.close()


if __name__ == "__main__":
    asyncio.run(fix())

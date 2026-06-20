"""
Creates the next month's partitions for transactions and audit_logs.
Run on the 25th of each month via cron:
    0 9 25 * * python scripts/create_partition.py
"""
import asyncio
import os
import sys
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import asyncpg
from app.config import settings


def next_month(d: date) -> date:
    month = d.month % 12 + 1
    year  = d.year + (1 if d.month == 12 else 0)
    return date(year, month, 1)


async def create_partitions():
    dsn = settings.DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(dsn)

    today = date.today()
    start = next_month(today)
    end   = next_month(start)

    suffix = start.strftime("%Y_%m")
    start_str = start.isoformat()
    end_str   = end.isoformat()

    for parent in ("transactions", "audit_logs"):
        partition_name = f"{parent}_{suffix}"
        sql = f"""
            CREATE TABLE IF NOT EXISTS {partition_name}
            PARTITION OF {parent}
            FOR VALUES FROM ('{start_str}') TO ('{end_str}');
        """
        await conn.execute(sql)
        print(f"✅ Created partition {partition_name} ({start_str} → {end_str})")

    await conn.close()


if __name__ == "__main__":
    asyncio.run(create_partitions())

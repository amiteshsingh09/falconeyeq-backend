"""
Queue all PENDING transactions for ML scoring.
Run once after direct DB import to backfill risk scores.

Usage: python scripts/queue_pending.py
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import asyncpg
from app.config import settings


async def queue_pending():
    dsn = settings.DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(dsn)

    rows = await conn.fetch(
        """
        SELECT id, org_id FROM transactions
        WHERE risk_calculated_at IS NULL
        ORDER BY date_created DESC
        """
    )

    print(f"Found {len(rows)} PENDING transactions to score...")

    from app.ml.tasks import score_transaction

    batch_size = 500
    queued = 0
    for i, row in enumerate(rows):
        score_transaction.apply_async(
            args=[str(row["id"]), str(row["org_id"])],
            queue="scoring",
        )
        queued += 1
        if queued % batch_size == 0:
            print(f"  Queued {queued}/{len(rows)}...")

    print(f"Done — {queued} tasks queued. Celery worker will now score them.")
    await conn.close()


if __name__ == "__main__":
    asyncio.run(queue_pending())

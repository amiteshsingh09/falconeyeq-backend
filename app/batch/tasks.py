"""
Batch Tasks — Production Celery Workers
=======================================

Tasks in this file:
  process_ingested_batch  — runs after webhook bulk insert, resolves NULL customer_ids
  retry_failed_batches    — cron monitor, re-queues FAILED batches every 2 min
  build_daily_summaries   — nightly 5:00 AM
  aggregate_weekly_monthly— nightly 5:30 AM
  update_customer_profiles— nightly 6:00 AM
  run_batch_scoring       — nightly 6:30 AM
  generate_alerts         — nightly 8:00 AM
  ensure_next_partition   — monthly, 25th at 3 AM
"""

import logging
from contextlib import contextmanager
from datetime import date, datetime, timedelta

from celery import Task
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.celery_app import celery_app
from app.config import settings

logger = logging.getLogger(__name__)

# Sync SQLAlchemy engine for Celery tasks (Celery workers are sync)
_engine = create_engine(
    settings.DATABASE_URL.replace("postgresql+asyncpg", "postgresql"),
    pool_size=5,
    max_overflow=10,
    pool_pre_ping=True,
)
_SessionLocal = sessionmaker(bind=_engine)


@contextmanager
def get_sync_db():
    """Sync DB session context manager for Celery tasks."""
    session = _SessionLocal()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


# ─────────────────────────────────────────────────────────────────────────────
# POST-INGESTION: Customer ID Resolution + Batch Completion
# ─────────────────────────────────────────────────────────────────────────────

class RetryableTask(Task):
    """Base class with DLQ logging on permanent failure."""
    abstract = True

    def on_failure(self, exc, task_id, args, kwargs, einfo):
        batch_id = args[0] if args else "unknown"
        logger.error(
            f"[DLQ] Batch {batch_id} permanently failed after all retries. "
            f"Error: {exc}. Marked as DEAD in ingestion_batches."
        )


@celery_app.task(
    bind=True,
    base=RetryableTask,
    name="app.batch.tasks.process_ingested_batch",
    queue="ingestion",
    max_retries=3,
    default_retry_delay=60,       # 60s → 120s → 240s (exponential)
    acks_late=True,               # don't ack until task completes = no data loss on crash
    reject_on_worker_lost=True,   # re-queue if worker process dies mid-task
)
def process_ingested_batch(self, batch_id: str, org_id: str):
    """
    Runs after the webhook bulk insert completes.

    What it does:
      1. Finds transactions in this batch where sender_customer_id is NULL
         (can happen if the customer upsert had a race condition on first attempt)
      2. Resolves them using external_id → customers lookup
      3. Marks the batch COMPLETED in ingestion_batches

    Retries: up to 3 times with exponential backoff (60s, 120s, 240s).
    On permanent failure: batch marked DEAD for ops team to investigate.
    """
    try:
        with get_sync_db() as db:
            # Find unresolved customer links in this batch
            null_custs = db.execute(
                text("""
                    SELECT id,
                           card_first_six,
                           card_last_four,
                           sender_first_name,
                           sender_last_name,
                           sender_country
                    FROM   transactions
                    WHERE  ingestion_batch_id = :bid
                      AND  sender_customer_id IS NULL
                      AND  org_id = :org_id
                """),
                {"bid": batch_id, "org_id": org_id},
            ).mappings().all()

            resolved = 0
            for txn in null_custs:
                # Rebuild external_id same way as TransactionRow.external_id property
                eid = None
                if txn["card_first_six"] and txn["card_last_four"]:
                    eid = f"{txn['card_first_six']}_{txn['card_last_four']}"
                elif txn["sender_first_name"] and txn["sender_last_name"] and txn["sender_country"]:
                    name = f"{txn['sender_first_name']}_{txn['sender_last_name']}".upper().strip()
                    eid = f"{name}_{txn['sender_country']}"

                if eid:
                    cust = db.execute(
                        text("""
                            SELECT id FROM customers
                            WHERE org_id = :org_id AND external_id = :eid
                        """),
                        {"org_id": org_id, "eid": eid},
                    ).fetchone()

                    if cust:
                        db.execute(
                            text("""
                                UPDATE transactions
                                SET sender_customer_id = :cid
                                WHERE id = :tid
                            """),
                            {"cid": str(cust[0]), "tid": str(txn["id"])},
                        )
                        resolved += 1

            db.commit()

            # Mark batch COMPLETED
            db.execute(
                text("""
                    UPDATE ingestion_batches
                    SET status        = 'COMPLETED',
                        accepted_rows = total_rows,
                        completed_at  = NOW(),
                        attempt_count = attempt_count + 1
                    WHERE id = :id
                """),
                {"id": batch_id},
            )
            db.commit()

            logger.info(
                f"Batch {batch_id} completed. "
                f"Resolved {resolved} NULL customer_id(s) from {len(null_custs)} candidates."
            )

    except Exception as exc:
        retry_num = self.request.retries
        backoff   = 60 * (2 ** retry_num)  # 60, 120, 240 seconds

        try:
            with get_sync_db() as db:
                if retry_num >= self.max_retries - 1:
                    # Final failure — mark DEAD
                    db.execute(
                        text("""
                            UPDATE ingestion_batches
                            SET status        = 'DEAD',
                                last_error    = :err,
                                attempt_count = attempt_count + 1
                            WHERE id = :id
                        """),
                        {"err": str(exc)[:1000], "id": batch_id},
                    )
                    logger.error(f"Batch {batch_id} moved to DEAD after {retry_num + 1} attempts.")
                else:
                    db.execute(
                        text("""
                            UPDATE ingestion_batches
                            SET status        = 'RETRYING',
                                last_error    = :err,
                                attempt_count = attempt_count + 1,
                                next_retry_at = NOW() + :delay * INTERVAL '1 second'
                            WHERE id = :id
                        """),
                        {"err": str(exc)[:1000], "id": batch_id, "delay": backoff},
                    )
                    logger.warning(
                        f"Batch {batch_id} attempt {retry_num + 1} failed. "
                        f"Retrying in {backoff}s. Error: {exc}"
                    )
                db.commit()
        except Exception as db_exc:
            logger.error(f"Could not update batch status for {batch_id}: {db_exc}")

        raise self.retry(exc=exc, countdown=backoff)


# ─────────────────────────────────────────────────────────────────────────────
# RETRY MONITOR — runs every 2 minutes via Celery Beat
# ─────────────────────────────────────────────────────────────────────────────

@celery_app.task(
    name="app.batch.tasks.retry_failed_batches",
    queue="retry",
)
def retry_failed_batches():
    """
    Cron task: runs every 2 minutes.
    Finds FAILED or RETRYING batches whose next_retry_at has passed
    and re-queues them for processing.
    Nothing is permanently lost — batches stay in DB until resolved.
    """
    with get_sync_db() as db:
        batches = db.execute(
            text("""
                SELECT id, org_id, attempt_count, max_attempts
                FROM   ingestion_batches
                WHERE  status IN ('FAILED', 'RETRYING')
                  AND  next_retry_at <= NOW()
                  AND  attempt_count < max_attempts
                ORDER BY next_retry_at ASC
                LIMIT  50
            """)
        ).mappings().all()

        requeued = 0
        for batch in batches:
            process_ingested_batch.apply_async(
                args=[str(batch["id"]), str(batch["org_id"])],
                queue="ingestion",
            )
            requeued += 1
            logger.info(
                f"Re-queued batch {batch['id']} "
                f"(attempt {batch['attempt_count'] + 1}/{batch['max_attempts']})"
            )

        if requeued:
            logger.info(f"Retry monitor: re-queued {requeued} batch(es).")


# ─────────────────────────────────────────────────────────────────────────────
# NIGHTLY PIPELINE STUBS
# These are called by Celery Beat — implementations live in the batch modules.
# They are defined here so the router is in one file.
# ─────────────────────────────────────────────────────────────────────────────

@celery_app.task(name="app.batch.tasks.build_daily_summaries", queue="summarize")
def build_daily_summaries(target_date: str = None):
    """5:00 AM — aggregate yesterday's transactions into customer_daily_summary."""
    from app.batch.summarize import run_daily_summaries
    d = date.fromisoformat(target_date) if target_date else date.today() - timedelta(days=1)
    run_daily_summaries(d)


@celery_app.task(name="app.batch.tasks.aggregate_weekly_monthly", queue="summarize")
def aggregate_weekly_monthly(target_date: str = None):
    """5:30 AM — roll daily summaries into weekly + monthly buckets."""
    from app.batch.summarize import run_weekly_monthly
    d = date.fromisoformat(target_date) if target_date else date.today() - timedelta(days=1)
    run_weekly_monthly(d)


@celery_app.task(name="app.batch.tasks.update_customer_profiles", queue="summarize")
def update_customer_profiles():
    """6:00 AM — recompute avg/stddev baselines for all active customers."""
    from app.batch.summarize import run_profile_update
    run_profile_update()


@celery_app.task(name="app.batch.tasks.run_batch_scoring", queue="scoring")
def run_batch_scoring(target_date: str = None):
    """6:30 AM — score all PENDING transactions using XGBoost + Isolation Forest."""
    from app.batch.scoring import run_scoring
    d = date.fromisoformat(target_date) if target_date else date.today() - timedelta(days=1)
    run_scoring(d)


@celery_app.task(name="app.batch.tasks.generate_alerts", queue="alerts")
def generate_alerts(target_date: str = None):
    """8:00 AM — generate UNASSIGNED alerts for HIGH/MEDIUM customers."""
    from app.batch.alerts import run_alert_generation
    d = date.fromisoformat(target_date) if target_date else date.today() - timedelta(days=1)
    run_alert_generation(d)


@celery_app.task(name="app.batch.tasks.ensure_next_partition", queue="partitions")
def ensure_next_partition():
    """25th of each month — pre-create next month's transaction partition."""
    from app.batch.partition import create_next_partition
    create_next_partition()

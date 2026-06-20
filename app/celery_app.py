"""
Celery Application — Production Configuration
=============================================

Queues:
  ingestion  — post-ingest batch processing (customer ID resolution)
  scoring    — nightly ML batch scoring (XGBoost + Isolation Forest)
  summarize  — nightly aggregation (daily/weekly/monthly summaries)
  alerts     — alert generation after scoring
  partitions — monthly partition creation
  retry      — monitors failed batches every 2 minutes
  default    — catch-all
"""

from celery import Celery
from celery.schedules import crontab

from app.config import settings

celery_app = Celery(
    "falcon_iq",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=[
        "app.ml.tasks",
        "app.batch.tasks",
    ],
)

celery_app.conf.update(
    # ── Serialization ────────────────────────────────────────────────────────
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,

    # ── Reliability — critical for regulatory data integrity ─────────────────
    task_acks_late=True,              # task not acked until it completes successfully
    task_reject_on_worker_lost=True,  # re-queue task if worker crashes mid-execution
    worker_prefetch_multiplier=1,     # one task at a time per worker slot (fair dispatch)
    task_track_started=True,

    # ── Queue Routing ────────────────────────────────────────────────────────
    task_routes={
        # Ingestion (post-webhook processing)
        "app.batch.tasks.process_ingested_batch": {"queue": "ingestion"},
        "app.batch.tasks.retry_failed_batches":   {"queue": "retry"},

        # Nightly pipeline
        "app.batch.tasks.build_daily_summaries":      {"queue": "summarize"},
        "app.batch.tasks.aggregate_weekly_monthly":   {"queue": "summarize"},
        "app.batch.tasks.update_customer_profiles":   {"queue": "summarize"},
        "app.batch.tasks.run_batch_scoring":          {"queue": "scoring"},
        "app.batch.tasks.generate_alerts":            {"queue": "alerts"},
        "app.batch.tasks.ensure_next_partition":      {"queue": "partitions"},

        # ML (keep existing routes)
        "app.ml.tasks.score_transaction": {"queue": "scoring"},
        "app.ml.tasks.score_batch":       {"queue": "scoring"},
    },
    task_default_queue="default",

    # ── Beat Schedule (Cron Jobs) ────────────────────────────────────────────
    beat_schedule={
        # Nightly pipeline (runs in sequence via chain, triggered by first job)
        "build-daily-summaries": {
            "task": "app.batch.tasks.build_daily_summaries",
            "schedule": crontab(hour=5, minute=0),
            "options": {"queue": "summarize"},
        },
        "aggregate-weekly-monthly": {
            "task": "app.batch.tasks.aggregate_weekly_monthly",
            "schedule": crontab(hour=5, minute=30),
            "options": {"queue": "summarize"},
        },
        "update-customer-profiles": {
            "task": "app.batch.tasks.update_customer_profiles",
            "schedule": crontab(hour=6, minute=0),
            "options": {"queue": "summarize"},
        },
        "run-batch-scoring": {
            "task": "app.batch.tasks.run_batch_scoring",
            "schedule": crontab(hour=6, minute=30),
            "options": {"queue": "scoring"},
        },
        "generate-alerts": {
            "task": "app.batch.tasks.generate_alerts",
            "schedule": crontab(hour=8, minute=0),
            "options": {"queue": "alerts"},
        },
        # Partition creation — runs on 25th of every month at 3 AM
        "ensure-next-partition": {
            "task": "app.batch.tasks.ensure_next_partition",
            "schedule": crontab(day_of_month=25, hour=3, minute=0),
            "options": {"queue": "partitions"},
        },
        # Retry monitor — runs every 2 minutes, picks up FAILED/RETRYING batches
        "retry-failed-batches": {
            "task": "app.batch.tasks.retry_failed_batches",
            "schedule": crontab(minute="*/2"),
            "options": {"queue": "retry"},
        },
    },
)

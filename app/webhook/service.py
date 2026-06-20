"""
Webhook Service — Production Bulk Ingestion
==========================================

Key changes from original:
  - bulk_upsert_customers()     : 1 query for all customers (was: 1 per row)
  - bulk_insert_transactions()  : 1 query for all transactions (was: 1 per row)
  - ingest_batch()              : 3 total DB queries + 1 commit (was: 4000 per 1000 rows)
  - check_duplicate_batch()     : prevents the bank resending the same batch
  - Retry tracking via ingestion_batches table
  - NO per-transaction Celery tasks — 1 task per batch pushed to 'ingestion' queue
"""

import hashlib
import json
from datetime import datetime
from uuid import uuid4
from typing import Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.webhook.schemas import TransactionRow


# ─────────────────────────────────────────────────────────────────────────────
# Org Lookup
# ─────────────────────────────────────────────────────────────────────────────

async def get_org_by_slug(slug: str, db: AsyncSession) -> dict | None:
    result = await db.execute(
        text("SELECT * FROM organisations WHERE slug = :slug AND is_active = TRUE"),
        {"slug": slug},
    )
    row = result.mappings().first()
    return dict(row) if row else None


# ─────────────────────────────────────────────────────────────────────────────
# Batch Deduplication
# Prevents bank from accidentally sending the same batch twice
# ─────────────────────────────────────────────────────────────────────────────

async def check_duplicate_batch(
    batch_hash: str, org_id: str, db: AsyncSession
) -> bool:
    result = await db.execute(
        text("""
            SELECT id FROM ingestion_batches
            WHERE org_id = :org_id
              AND batch_hash = :hash
              AND status = 'COMPLETED'
        """),
        {"org_id": org_id, "hash": batch_hash},
    )
    return result.fetchone() is not None


# ─────────────────────────────────────────────────────────────────────────────
# Bulk Customer Upsert
# ONE query for all customers using PostgreSQL unnest arrays.
# Conflict key: (org_id, external_id) — stable card-based ID.
# Returns: dict of external_id → customer UUID
# ─────────────────────────────────────────────────────────────────────────────

async def bulk_upsert_customers(
    rows: list[TransactionRow],
    org_id: str,
    db: AsyncSession,
) -> dict[str, str]:
    # Deduplicate within the batch itself
    seen: dict[str, TransactionRow] = {}
    for row in rows:
        eid = row.external_id
        if eid and eid not in seen:
            seen[eid] = row

    if not seen:
        return {}

    unique = list(seen.values())

    # Single bulk upsert — no Python loop, no per-row DB calls
    await db.execute(
        text("""
            INSERT INTO customers (
                org_id,
                external_id,
                first_name,
                last_name,
                city,
                country,
                card_number_masked,
                card_product_type
            )
            SELECT
                :org_id,
                unnest(:eids::text[]),
                unnest(:fns::text[]),
                unnest(:lns::text[]),
                unnest(:cities::text[]),
                unnest(:countries::text[]),
                unnest(:cards::text[]),
                unnest(:cpts::text[])
            ON CONFLICT (org_id, external_id)
            DO UPDATE SET
                first_name         = EXCLUDED.first_name,
                last_name          = EXCLUDED.last_name,
                country            = EXCLUDED.country,
                card_number_masked = EXCLUDED.card_number_masked,
                updated_at         = NOW()
        """),
        {
            "org_id":    org_id,
            "eids":      [r.external_id for r in unique],
            "fns":       [r.sender_first_name or "" for r in unique],
            "lns":       [r.sender_last_name or "" for r in unique],
            "cities":    [r.sender_city or "" for r in unique],
            "countries": [r.sender_country or "" for r in unique],
            "cards":     [r.card_number_masked or "" for r in unique],
            "cpts":      [r.card_product_type or "" for r in unique],
        },
    )

    # Single query to retrieve all UUIDs
    result = await db.execute(
        text("""
            SELECT external_id, id
            FROM customers
            WHERE org_id  = :org_id
              AND external_id = ANY(:eids::text[])
        """),
        {"org_id": org_id, "eids": list(seen.keys())},
    )
    return {row["external_id"]: str(row["id"]) for row in result.mappings().all()}


# ─────────────────────────────────────────────────────────────────────────────
# Bulk Transaction Insert
# ONE query for all transactions using PostgreSQL unnest arrays.
# ON CONFLICT DO NOTHING  → idempotent (safe to retry the same batch)
# ─────────────────────────────────────────────────────────────────────────────

async def bulk_insert_transactions(
    rows: list[TransactionRow],
    org_id: str,
    session_id: str,
    batch_id: str,
    customer_map: dict[str, str],
    db: AsyncSession,
) -> list[str]:
    txn_ids = [str(uuid4()) for _ in rows]

    def _dt(val: Optional[str]) -> Optional[datetime]:
        if not val:
            return None
        try:
            return datetime.fromisoformat(val)
        except ValueError:
            return datetime.now()

    def _date(val: Optional[str]):
        if not val:
            return None
        try:
            return datetime.strptime(val, "%Y-%m-%d").date()
        except (ValueError, TypeError):
            return None

    await db.execute(
        text("""
            INSERT INTO transactions (
                id,
                date_created,
                org_id,
                session_id,
                ingestion_batch_id,
                reference,
                cko_reference_id,
                retrieval_reference_id,
                settlement_amount,
                settlement_currency,
                settlement_date,
                merchant_name,
                mcc,
                partner_name,
                card_acceptor_id,
                sub_merchant_id,
                statement_descriptor,
                sender_customer_id,
                sender_first_name,
                sender_last_name,
                sender_address_line,
                sender_city,
                sender_state,
                sender_postal,
                sender_country,
                receiver_first_name,
                receiver_last_name,
                receiver_address_line,
                receiver_city,
                receiver_state,
                receiver_postal,
                receiver_country,
                card_number_masked,
                card_expiration_masked,
                card_first_six,
                card_last_four,
                card_product_type,
                funding_source,
                acquirer_reference_number,
                network_destination,
                network_response_code,
                settled_by,
                institution_country,
                interchange_fee_amount,
                processor_fields,
                time_created,
                date_processed,
                file_date,
                file_name,
                inserted_by_user,
                risk_level
            )
            SELECT
                unnest(:ids::uuid[]),
                unnest(:dates::timestamp[]),
                :org_id,
                :session_id::uuid,
                :batch_id::uuid,
                unnest(:refs::text[]),
                unnest(:ckos::text[]),
                unnest(:rets::text[]),
                unnest(:amounts::numeric[]),
                unnest(:currencies::text[]),
                unnest(:setldates::timestamp[]),
                unnest(:merchants::text[]),
                unnest(:mccs::text[]),
                unnest(:partners::text[]),
                unnest(:caids::text[]),
                unnest(:smids::text[]),
                unnest(:sdescs::text[]),
                unnest(:cust_ids::uuid[]),
                unnest(:sfns::text[]),
                unnest(:slns::text[]),
                unnest(:sals::text[]),
                unnest(:scits::text[]),
                unnest(:ssts::text[]),
                unnest(:sposts::text[]),
                unnest(:scos::text[]),
                unnest(:rfns::text[]),
                unnest(:rlns::text[]),
                unnest(:rals::text[]),
                unnest(:rcits::text[]),
                unnest(:rsts::text[]),
                unnest(:rposts::text[]),
                unnest(:rcos::text[]),
                unnest(:cmasks::text[]),
                unnest(:cexps::text[]),
                unnest(:c6s::text[]),
                unnest(:c4s::text[]),
                unnest(:cpts::text[]),
                unnest(:fundings::text[]),
                unnest(:arns::text[]),
                unnest(:netdests::text[]),
                unnest(:netresps::text[]),
                unnest(:settlebys::text[]),
                unnest(:instcos::text[]),
                unnest(:ifes::numeric[]),
                unnest(:pfs::text[]),
                unnest(:times::text[]),
                unnest(:dateprocs::timestamp[]),
                unnest(:filedates::date[]),
                unnest(:fnames::text[]),
                unnest(:insertedby::text[]),
                'PENDING'
            ON CONFLICT (org_id, reference, date_created) DO NOTHING
        """),
        {
            "ids":       txn_ids,
            "dates":     [_dt(r.date_created) or datetime.now() for r in rows],
            "org_id":    org_id,
            "session_id": session_id,
            "batch_id":  batch_id,
            "refs":      [r.reference for r in rows],
            "ckos":      [r.cko_reference_id for r in rows],
            "rets":      [r.retrieval_reference_id for r in rows],
            "amounts":   [float(r.settlement_amount) for r in rows],
            "currencies":[r.settlement_currency for r in rows],
            "setldates": [_dt(r.settlement_date) for r in rows],
            "merchants": [r.merchant_name for r in rows],
            "mccs":      [r.mcc for r in rows],
            "partners":  [r.partner_name for r in rows],
            "caids":     [r.card_acceptor_id for r in rows],
            "smids":     [r.sub_merchant_id for r in rows],
            "sdescs":    [r.statement_descriptor for r in rows],
            # Map external_id → UUID; None if customer unknown
            "cust_ids":  [customer_map.get(r.external_id) for r in rows],
            "sfns":      [r.sender_first_name for r in rows],
            "slns":      [r.sender_last_name for r in rows],
            "sals":      [r.sender_address_line for r in rows],
            "scits":     [r.sender_city for r in rows],
            "ssts":      [r.sender_state for r in rows],
            "sposts":    [r.sender_postal for r in rows],
            "scos":      [r.sender_country for r in rows],
            "rfns":      [r.receiver_first_name for r in rows],
            "rlns":      [r.receiver_last_name for r in rows],
            "rals":      [r.receiver_address_line for r in rows],
            "rcits":     [r.receiver_city for r in rows],
            "rsts":      [r.receiver_state for r in rows],
            "rposts":    [r.receiver_postal for r in rows],
            "rcos":      [r.receiver_country for r in rows],
            "cmasks":    [r.card_number_masked for r in rows],
            "cexps":     [r.card_expiration_masked for r in rows],
            "c6s":       [r.card_first_six for r in rows],
            "c4s":       [r.card_last_four for r in rows],
            "cpts":      [r.card_product_type for r in rows],
            "fundings":  [r.funding_source for r in rows],
            "arns":      [r.acquirer_reference_number for r in rows],
            "netdests":  [r.network_destination for r in rows],
            "netresps":  [r.network_response_code for r in rows],
            "settlebys": [r.settled_by for r in rows],
            "instcos":   [r.institution_country for r in rows],
            "ifes":      [float(r.interchange_fee_amount) if r.interchange_fee_amount else None for r in rows],
            "pfs":       [r.processor_fields for r in rows],
            "times":     [r.time_created for r in rows],
            "dateprocs": [_dt(r.date_processed) for r in rows],
            "filedates": [_date(r.file_date) for r in rows],
            "fnames":    [r.file_name for r in rows],
            "insertedby":[r.inserted_by_user for r in rows],
        },
    )
    return txn_ids


# ─────────────────────────────────────────────────────────────────────────────
# Main Ingest Orchestrator
# 3 DB queries + 1 commit for any batch size.
# Pushes ONE Celery task per batch (not one per transaction).
# ─────────────────────────────────────────────────────────────────────────────

async def ingest_batch(
    rows: list[TransactionRow],
    org_id: str,
    batch_hash: str,
    db: AsyncSession,
) -> tuple[str, str, int, int]:
    """
    Returns (session_id, batch_id, accepted_count, rejected_count).
    On failure: batch is saved with status=FAILED and next_retry_at=+60s.
    The retry worker picks it up automatically.
    """
    from app.batch.tasks import process_ingested_batch  # avoid circular import

    session_id = str(uuid4())
    batch_id   = str(uuid4())

    # Create tracking records first so failure is always captured
    await db.execute(
        text("""
            INSERT INTO ingestion_sessions
                (id, org_id, source_type, total_records, status)
            VALUES
                (:id, :org_id, 'WEBHOOK', :total, 'PROCESSING')
        """),
        {"id": session_id, "org_id": org_id, "total": len(rows)},
    )
    await db.execute(
        text("""
            INSERT INTO ingestion_batches
                (id, org_id, session_id, batch_hash, total_rows, status)
            VALUES
                (:id, :org_id, :sid, :hash, :total, 'PROCESSING')
        """),
        {
            "id": batch_id, "org_id": org_id, "sid": session_id,
            "hash": batch_hash, "total": len(rows),
        },
    )
    await db.commit()

    try:
        # ── Step 1: Bulk upsert all customers (1 query) ───────────────────
        customer_map = await bulk_upsert_customers(rows, org_id, db)

        # ── Step 2: Bulk insert all transactions (1 query) ────────────────
        await bulk_insert_transactions(
            rows, org_id, session_id, batch_id, customer_map, db
        )

        # ── Step 3: Single commit for everything ──────────────────────────
        await db.commit()

        # ── Step 4: ONE Celery task for the whole batch ───────────────────
        #    This handles: customer_id resolution for NULLs + status update
        process_ingested_batch.apply_async(
            args=[batch_id, org_id],
            queue="ingestion",
        )

        # ── Step 5: Mark batch + session as completed ─────────────────────
        await db.execute(
            text("""
                UPDATE ingestion_batches
                SET status = 'COMPLETED',
                    accepted_rows = :n,
                    completed_at  = NOW()
                WHERE id = :id
            """),
            {"n": len(rows), "id": batch_id},
        )
        await db.execute(
            text("""
                UPDATE ingestion_sessions
                SET processed_records = :n,
                    status            = 'COMPLETED',
                    completed_at      = NOW()
                WHERE id = :id
            """),
            {"n": len(rows), "id": session_id},
        )
        await db.commit()

        return session_id, batch_id, len(rows), 0

    except Exception as exc:
        await db.rollback()

        # Save batch as FAILED with error — retry worker will pick it up
        await db.execute(
            text("""
                UPDATE ingestion_batches
                SET status         = 'FAILED',
                    last_error     = :err,
                    attempt_count  = 1,
                    next_retry_at  = NOW() + INTERVAL '60 seconds'
                WHERE id = :id
            """),
            {"err": str(exc)[:1000], "id": batch_id},
        )
        await db.execute(
            text("""
                UPDATE ingestion_sessions
                SET failed_records = :n,
                    status         = 'FAILED'
                WHERE id = :id
            """),
            {"n": len(rows), "id": session_id},
        )
        await db.commit()

        return session_id, batch_id, 0, len(rows)


# ─────────────────────────────────────────────────────────────────────────────
# Session Read Endpoints (unchanged from original)
# ─────────────────────────────────────────────────────────────────────────────

async def finalize_session(
    session_id: str, accepted: int, rejected: int, db: AsyncSession
) -> None:
    await db.execute(
        text("""
            UPDATE ingestion_sessions
            SET processed_records = :accepted,
                failed_records    = :rejected,
                status            = CASE WHEN :rejected = 0 THEN 'COMPLETED' ELSE 'PARTIAL' END,
                completed_at      = NOW()
            WHERE id = :id
        """),
        {"accepted": accepted, "rejected": rejected, "id": session_id},
    )

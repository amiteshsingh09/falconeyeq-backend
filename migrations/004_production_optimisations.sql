-- ============================================================================
-- Migration 004 — Production Optimisations
-- Run this manually in your PostgreSQL database (psql or pgAdmin)
--
-- What this does:
--   1. Adds external_id to customers  (stable upsert key — replaces name matching)
--   2. Adds ingestion_batch_id to transactions  (links txn to its batch for retry)
--   3. Creates ingestion_batches table  (retry ledger — tracks every batch)
--   4. Creates failed_rows table  (Dead Letter Queue — nothing is ever lost)
--   5. Adds 5 new indexes for performance
--
-- Safe to run multiple times (all statements use IF NOT EXISTS / IF EXISTS).
-- ============================================================================

BEGIN;

-- ── 1. CUSTOMERS — Add stable external_id column ─────────────────────────────
--
-- external_id is the bank's own customer identifier (or card-derived key).
-- This replaces the broken first_name+last_name conflict matching.
-- A duplicate customer arriving twice now safely UPSERTS instead of creating
-- a second record or returning NULL.

ALTER TABLE customers
    ADD COLUMN IF NOT EXISTS external_id VARCHAR(100);

-- Unique index — this is the conflict target for all future upserts
CREATE UNIQUE INDEX IF NOT EXISTS idx_cust_external_id
    ON customers(org_id, external_id)
    WHERE external_id IS NOT NULL;

-- Backfill: use card_number_masked for any existing customers that have it
UPDATE customers
SET external_id = card_number_masked
WHERE external_id IS NULL
  AND card_number_masked IS NOT NULL
  AND card_number_masked <> '';

-- ── 2. TRANSACTIONS — Add ingestion_batch_id column ──────────────────────────
--
-- Links every transaction to the batch it arrived in.
-- Needed for: retry logic, partial failure recovery, batch-level reporting.

ALTER TABLE transactions
    ADD COLUMN IF NOT EXISTS ingestion_batch_id UUID;

-- Index for fast batch-level lookups
CREATE INDEX IF NOT EXISTS idx_txn_batch
    ON transactions(ingestion_batch_id)
    WHERE ingestion_batch_id IS NOT NULL;

-- ── 3. ingestion_batches TABLE ────────────────────────────────────────────────
--
-- The retry ledger. One row per webhook batch call.
-- Tracks status through: PENDING → PROCESSING → COMPLETED | FAILED → RETRYING → DEAD
--
-- status meanings:
--   PENDING    — received but worker not yet picked up
--   PROCESSING — worker is actively processing
--   COMPLETED  — all rows stored, customer IDs resolved
--   FAILED     — attempt failed, scheduled for retry
--   RETRYING   — retry scheduled (next_retry_at set)
--   DEAD       — all 3 retries exhausted, needs manual ops review

CREATE TABLE IF NOT EXISTS ingestion_batches (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          UUID        NOT NULL REFERENCES organisations(id),
    session_id      UUID        REFERENCES ingestion_sessions(id),

    -- Batch identity
    batch_index     INTEGER     NOT NULL DEFAULT 1,
    batch_hash      VARCHAR(64),          -- SHA-256 of sorted reference IDs for dedup

    -- Status
    status          VARCHAR(20) NOT NULL DEFAULT 'PENDING',

    -- Row counts
    total_rows      INTEGER     NOT NULL DEFAULT 0,
    accepted_rows   INTEGER              DEFAULT 0,
    rejected_rows   INTEGER              DEFAULT 0,
    duplicate_rows  INTEGER              DEFAULT 0,

    -- Retry tracking
    attempt_count   INTEGER     NOT NULL DEFAULT 0,
    max_attempts    INTEGER     NOT NULL DEFAULT 3,
    last_error      TEXT,
    next_retry_at   TIMESTAMP,

    -- Timing
    received_at     TIMESTAMP   NOT NULL DEFAULT NOW(),
    started_at      TIMESTAMP,
    completed_at    TIMESTAMP,
    created_at      TIMESTAMP   NOT NULL DEFAULT NOW()
);

-- Query: "show me all failed batches ready for retry"
CREATE INDEX IF NOT EXISTS idx_batch_org_status
    ON ingestion_batches(org_id, status, received_at DESC);

-- Query: retry monitor — "find batches whose next_retry_at has passed"
CREATE INDEX IF NOT EXISTS idx_batch_retry
    ON ingestion_batches(status, next_retry_at)
    WHERE status IN ('FAILED', 'RETRYING');

-- Deduplication: prevents same batch from being processed twice
CREATE UNIQUE INDEX IF NOT EXISTS idx_batch_hash
    ON ingestion_batches(org_id, batch_hash)
    WHERE batch_hash IS NOT NULL;

-- ── 4. failed_rows TABLE (Dead Letter Queue) ──────────────────────────────────
--
-- Individual rows that could not be processed even after batch retries.
-- Regulatory requirement: NOTHING is ever permanently discarded.
-- Ops team can query this, investigate errors, and manually reprocess.
--
-- error_type values:
--   VALIDATION  — Pydantic validation failed (bad data from bank)
--   DB_ERROR    — Database error during insert
--   CONSTRAINT  — Unique constraint / FK violation
--   TIMEOUT     — DB or network timeout

CREATE TABLE IF NOT EXISTS failed_rows (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          UUID        NOT NULL REFERENCES organisations(id),
    batch_id        UUID        REFERENCES ingestion_batches(id),
    row_index       INTEGER,              -- position in original batch (0-indexed)
    raw_row         JSONB       NOT NULL, -- original data — stored for reprocessing
    error_type      VARCHAR(100),
    error_message   TEXT,
    can_retry       BOOLEAN     NOT NULL DEFAULT TRUE,
    retried         BOOLEAN     NOT NULL DEFAULT FALSE,
    resolved        BOOLEAN     NOT NULL DEFAULT FALSE,
    resolved_by     UUID        REFERENCES users(id),
    resolved_at     TIMESTAMP,
    created_at      TIMESTAMP   NOT NULL DEFAULT NOW()
);

-- Query: "show me all unresolved failed rows for this org"
CREATE INDEX IF NOT EXISTS idx_failed_org
    ON failed_rows(org_id, resolved, created_at DESC);

-- Query: "show me all failed rows from batch X"
CREATE INDEX IF NOT EXISTS idx_failed_batch
    ON failed_rows(batch_id);

-- Query: JSONB search — find failed rows matching certain transaction data
CREATE INDEX IF NOT EXISTS idx_failed_row_data
    ON failed_rows USING gin(raw_row);

-- ── 5. ADDITIONAL TRANSACTION INDEXES ────────────────────────────────────────

-- For nightly batch scoring — find all PENDING transactions from yesterday
CREATE INDEX IF NOT EXISTS idx_txn_pending_date
    ON transactions(org_id, date_created)
    WHERE risk_level = 'PENDING';

-- For NULL customer_id resolution — find transactions without a linked customer
CREATE INDEX IF NOT EXISTS idx_txn_null_customer
    ON transactions(org_id, created_at)
    WHERE sender_customer_id IS NULL;

-- ── 6. VERIFICATION QUERIES ───────────────────────────────────────────────────
-- Run these after the migration to confirm everything was created correctly.

-- Should return the new columns on customers
SELECT column_name, data_type
FROM information_schema.columns
WHERE table_name = 'customers'
  AND column_name = 'external_id';

-- Should return the new column on transactions
SELECT column_name, data_type
FROM information_schema.columns
WHERE table_name = 'transactions'
  AND column_name = 'ingestion_batch_id';

-- Should list the new tables
SELECT table_name
FROM information_schema.tables
WHERE table_schema = 'public'
  AND table_name IN ('ingestion_batches', 'failed_rows')
ORDER BY table_name;

-- Should list all new indexes
SELECT indexname, tablename
FROM pg_indexes
WHERE schemaname = 'public'
  AND indexname IN (
    'idx_cust_external_id',
    'idx_txn_batch',
    'idx_batch_org_status',
    'idx_batch_retry',
    'idx_batch_hash',
    'idx_failed_org',
    'idx_failed_batch',
    'idx_failed_row_data',
    'idx_txn_pending_date',
    'idx_txn_null_customer'
  )
ORDER BY tablename, indexname;

COMMIT;

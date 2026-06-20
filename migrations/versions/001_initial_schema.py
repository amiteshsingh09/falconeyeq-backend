"""Initial schema — all 16 tables

Revision ID: 001
Revises:
Create Date: 2026-04-01
"""
from alembic import op

revision = "001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
-- ── 1. ORGANISATIONS ──────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS organisations (
    id                    UUID    PRIMARY KEY DEFAULT gen_random_uuid(),
    name                  VARCHAR(255) NOT NULL,
    slug                  VARCHAR(100) UNIQUE NOT NULL,
    subscription_tier     VARCHAR(30)  DEFAULT 'BASIC',
    txn_limit_per_month   BIGINT       DEFAULT 50000,
    risk_threshold_high   INTEGER      DEFAULT 70,
    risk_threshold_medium INTEGER      DEFAULT 40,
    goaml_enabled         BOOLEAN      DEFAULT FALSE,
    webhook_secret        TEXT,
    webhook_ips           TEXT[],
    is_active             BOOLEAN      DEFAULT TRUE,
    created_at            TIMESTAMP    DEFAULT NOW(),
    updated_at            TIMESTAMP    DEFAULT NOW()
);

-- ── 2. USERS ───────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS users (
    id                     UUID    PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id                 UUID    NOT NULL REFERENCES organisations(id),
    email                  VARCHAR(255) NOT NULL,
    hashed_password        TEXT    NOT NULL,
    name                   VARCHAR(255) NOT NULL,
    initials               VARCHAR(10),
    role                   VARCHAR(50)  NOT NULL,
    mfa_secret             TEXT,
    mfa_enabled            BOOLEAN DEFAULT FALSE,
    is_active              BOOLEAN DEFAULT TRUE,
    last_login             TIMESTAMP,
    failed_login_attempts  INTEGER DEFAULT 0,
    locked_until           TIMESTAMP,
    created_at             TIMESTAMP DEFAULT NOW(),
    updated_at             TIMESTAMP DEFAULT NOW(),
    UNIQUE(org_id, email)
);
CREATE INDEX IF NOT EXISTS idx_users_org  ON users(org_id);
CREATE INDEX IF NOT EXISTS idx_users_role ON users(org_id, role);

-- ── 3. CUSTOMERS ──────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS customers (
    id                  UUID    PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id              UUID    NOT NULL REFERENCES organisations(id),
    customer_number     VARCHAR(100),
    first_name          VARCHAR(255),
    last_name           VARCHAR(255),
    national_id_token   VARCHAR(255),
    passport_token      VARCHAR(255),
    date_of_birth       DATE,
    nationality         VARCHAR(100),
    phone               VARCHAR(50),
    email               VARCHAR(255),
    address_line        TEXT,
    city                VARCHAR(255),
    state               VARCHAR(255),
    postal_code         VARCHAR(50),
    country             VARCHAR(100),
    card_number_masked  VARCHAR(30),
    card_product_type   VARCHAR(100),
    account_currency    VARCHAR(10),
    employer            VARCHAR(255),
    industry_mcc        VARCHAR(20),
    risk_level          VARCHAR(20) DEFAULT 'LOW',
    risk_score          NUMERIC(5,2) DEFAULT 0,
    is_fatf             BOOLEAN DEFAULT FALSE,
    is_pep              BOOLEAN DEFAULT FALSE,
    is_sanctioned       BOOLEAN DEFAULT FALSE,
    total_transactions  BIGINT  DEFAULT 0,
    last_transaction_at TIMESTAMP,
    created_at          TIMESTAMP DEFAULT NOW(),
    updated_at          TIMESTAMP DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_cust_org        ON customers(org_id);
CREATE INDEX IF NOT EXISTS idx_cust_risk       ON customers(org_id, risk_level);
CREATE INDEX IF NOT EXISTS idx_cust_name       ON customers(org_id, last_name, first_name);
CREATE INDEX IF NOT EXISTS idx_cust_fatf       ON customers(org_id) WHERE is_fatf = TRUE;
CREATE INDEX IF NOT EXISTS idx_cust_sanctioned ON customers(org_id) WHERE is_sanctioned = TRUE;

-- ── 4. INGESTION_SESSIONS ─────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS ingestion_sessions (
    id                  UUID    PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id              UUID    NOT NULL REFERENCES organisations(id),
    uploaded_by         UUID    REFERENCES users(id),
    source_type         VARCHAR(50) DEFAULT 'WEBHOOK',
    file_name           VARCHAR(500),
    total_records       BIGINT  DEFAULT 0,
    processed_records   BIGINT  DEFAULT 0,
    failed_records      BIGINT  DEFAULT 0,
    high_count          INTEGER DEFAULT 0,
    medium_count        INTEGER DEFAULT 0,
    low_count           INTEGER DEFAULT 0,
    avg_risk_score      NUMERIC(5,2),
    total_volume        NUMERIC(20,2),
    status              VARCHAR(50) DEFAULT 'PROCESSING',
    started_at          TIMESTAMP DEFAULT NOW(),
    completed_at        TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_sessions_org ON ingestion_sessions(org_id, started_at);

-- ── 5. TRANSACTIONS (partitioned by month) ────────────────────────────────────
CREATE TABLE IF NOT EXISTS transactions (
    id                        UUID    NOT NULL DEFAULT gen_random_uuid(),
    date_created              TIMESTAMP NOT NULL,
    org_id                    UUID    NOT NULL REFERENCES organisations(id),
    session_id                UUID    REFERENCES ingestion_sessions(id),
    reference                 VARCHAR(255) NOT NULL,
    cko_reference_id          VARCHAR(255),
    retrieval_reference_id    VARCHAR(255),
    settlement_amount         NUMERIC(18,2) NOT NULL,
    settlement_currency       VARCHAR(10)   NOT NULL,
    settlement_date           TIMESTAMP,
    merchant_name             VARCHAR(255),
    mcc                       VARCHAR(20),
    partner_name              VARCHAR(255),
    card_acceptor_id          VARCHAR(255),
    sub_merchant_id           VARCHAR(255),
    statement_descriptor      VARCHAR(255),
    sender_customer_id        UUID REFERENCES customers(id),
    sender_first_name         VARCHAR(255),
    sender_last_name          VARCHAR(255),
    sender_address_line       TEXT,
    sender_city               VARCHAR(255),
    sender_state              VARCHAR(255),
    sender_postal             VARCHAR(50),
    sender_country            VARCHAR(100),
    receiver_customer_id      UUID REFERENCES customers(id),
    receiver_first_name       VARCHAR(255),
    receiver_last_name        VARCHAR(255),
    receiver_address_line     TEXT,
    receiver_city             VARCHAR(255),
    receiver_state            VARCHAR(255),
    receiver_postal           VARCHAR(50),
    receiver_country          VARCHAR(100),
    card_number_masked        VARCHAR(30),
    card_expiration_masked    VARCHAR(10),
    card_first_six            VARCHAR(10),
    card_last_four            VARCHAR(10),
    card_product_type         VARCHAR(100),
    funding_source            VARCHAR(100),
    acquirer_reference_number VARCHAR(255),
    network_destination       VARCHAR(100),
    network_response_code     VARCHAR(50),
    settled_by                VARCHAR(255),
    institution_country       VARCHAR(100),
    interchange_fee_amount    NUMERIC(18,2),
    processor_fields          TEXT,
    time_created              VARCHAR(20),
    date_processed            TIMESTAMP,
    file_date                 DATE,
    file_name                 VARCHAR(500),
    inserted_by_user          VARCHAR(255),
    risk_score                NUMERIC(5,2),
    risk_level                VARCHAR(20) DEFAULT 'PENDING',
    z_score                   NUMERIC(10,4),
    risk_flags                TEXT[],
    flag_count                INTEGER DEFAULT 0,
    is_fatf                   BOOLEAN DEFAULT FALSE,
    is_cross_border           BOOLEAN DEFAULT FALSE,
    risk_calculated_at        TIMESTAMP,
    created_at                TIMESTAMP DEFAULT NOW(),
    PRIMARY KEY (id, date_created)
) PARTITION BY RANGE (date_created);

CREATE TABLE IF NOT EXISTS transactions_2026_04 PARTITION OF transactions
    FOR VALUES FROM ('2026-04-01') TO ('2026-05-01');
CREATE TABLE IF NOT EXISTS transactions_2026_05 PARTITION OF transactions
    FOR VALUES FROM ('2026-05-01') TO ('2026-06-01');
CREATE TABLE IF NOT EXISTS transactions_2026_06 PARTITION OF transactions
    FOR VALUES FROM ('2026-06-01') TO ('2026-07-01');
CREATE TABLE IF NOT EXISTS transactions_2026_07 PARTITION OF transactions
    FOR VALUES FROM ('2026-07-01') TO ('2026-08-01');
CREATE TABLE IF NOT EXISTS transactions_2026_08 PARTITION OF transactions
    FOR VALUES FROM ('2026-08-01') TO ('2026-09-01');
CREATE TABLE IF NOT EXISTS transactions_2026_09 PARTITION OF transactions
    FOR VALUES FROM ('2026-09-01') TO ('2026-10-01');
CREATE TABLE IF NOT EXISTS transactions_2026_10 PARTITION OF transactions
    FOR VALUES FROM ('2026-10-01') TO ('2026-11-01');
CREATE TABLE IF NOT EXISTS transactions_2026_11 PARTITION OF transactions
    FOR VALUES FROM ('2026-11-01') TO ('2026-12-01');
CREATE TABLE IF NOT EXISTS transactions_2026_12 PARTITION OF transactions
    FOR VALUES FROM ('2026-12-01') TO ('2027-01-01');

CREATE UNIQUE INDEX IF NOT EXISTS idx_txn_ref      ON transactions(org_id, reference, date_created);
CREATE INDEX        IF NOT EXISTS idx_txn_org_date  ON transactions(org_id, date_created);
CREATE INDEX        IF NOT EXISTS idx_txn_risk       ON transactions(org_id, risk_level);
CREATE INDEX        IF NOT EXISTS idx_txn_sender     ON transactions(sender_customer_id);
CREATE INDEX        IF NOT EXISTS idx_txn_receiver   ON transactions(receiver_customer_id);
CREATE INDEX        IF NOT EXISTS idx_txn_pending    ON transactions(org_id, created_at)
    WHERE risk_level = 'PENDING';
CREATE INDEX        IF NOT EXISTS idx_txn_high       ON transactions(org_id, created_at)
    WHERE risk_level = 'HIGH';

-- ── 6. RISK_SCORES ────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS risk_scores (
    id              UUID    PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          UUID    NOT NULL REFERENCES organisations(id),
    transaction_id  UUID    NOT NULL,
    risk_score      NUMERIC(5,2) NOT NULL,
    risk_level      VARCHAR(20)  NOT NULL,
    z_score         NUMERIC(10,4),
    ml_version      VARCHAR(50),
    risk_flags      TEXT[],
    flag_count      INTEGER DEFAULT 0,
    shap_output     JSONB,
    feature_values  JSONB,
    calculated_at   TIMESTAMP DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_risk_txn  ON risk_scores(transaction_id);
CREATE INDEX        IF NOT EXISTS idx_risk_org   ON risk_scores(org_id, risk_level);
CREATE INDEX        IF NOT EXISTS idx_risk_date  ON risk_scores(org_id, calculated_at);
CREATE INDEX        IF NOT EXISTS idx_risk_shap  ON risk_scores USING gin(shap_output);

-- ── 7. RULE_ENGINE_HITS ───────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS rule_engine_hits (
    id              UUID    PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          UUID    NOT NULL REFERENCES organisations(id),
    transaction_id  UUID    NOT NULL,
    rule_id         VARCHAR(20)  NOT NULL,
    rule_name       VARCHAR(100) NOT NULL,
    threshold_value NUMERIC(18,2),
    actual_value    NUMERIC(18,2),
    description     TEXT,
    severity        VARCHAR(20) DEFAULT 'MEDIUM',
    fired_at        TIMESTAMP DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_rules_txn  ON rule_engine_hits(transaction_id);
CREATE INDEX IF NOT EXISTS idx_rules_org  ON rule_engine_hits(org_id, rule_id);
CREATE INDEX IF NOT EXISTS idx_rules_date ON rule_engine_hits(org_id, fired_at);

-- ── 8. SANCTIONS_MATCHES ──────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS sanctions_matches (
    id              UUID    PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          UUID    NOT NULL REFERENCES organisations(id),
    transaction_id  UUID    NOT NULL,
    customer_id     UUID    REFERENCES customers(id),
    list_name       VARCHAR(100) NOT NULL,
    match_type      VARCHAR(50)  NOT NULL,
    match_score     NUMERIC(5,2),
    matched_name    VARCHAR(500),
    input_name      VARCHAR(500),
    sanctions_ref   VARCHAR(255),
    action_taken    VARCHAR(50),
    reviewed_by     UUID    REFERENCES users(id),
    reviewed_at     TIMESTAMP,
    created_at      TIMESTAMP DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_sanctions_txn ON sanctions_matches(transaction_id);
CREATE INDEX IF NOT EXISTS idx_sanctions_org ON sanctions_matches(org_id, list_name);

-- ── 9. ALERTS ─────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS alerts (
    id                  UUID    PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id              UUID    NOT NULL REFERENCES organisations(id),
    transaction_id      UUID    NOT NULL,
    customer_id         UUID    REFERENCES customers(id),
    alert_code          VARCHAR(100) NOT NULL,
    risk_score          NUMERIC(5,2) NOT NULL,
    risk_level          VARCHAR(20)  NOT NULL,
    z_score             NUMERIC(10,4),
    flag_count          INTEGER DEFAULT 0,
    risk_flags          TEXT[],
    status              VARCHAR(50)  NOT NULL DEFAULT 'UNASSIGNED',
    assigned_to         UUID    REFERENCES users(id),
    assigned_at         TIMESTAMP,
    assigned_by         UUID    REFERENCES users(id),
    escalated_to        UUID    REFERENCES users(id),
    escalated_at        TIMESTAMP,
    escalation_reason   TEXT,
    resolution          VARCHAR(100),
    resolved_at         TIMESTAMP,
    analyst_notes       TEXT,
    goaml_submission_id UUID,
    created_at          TIMESTAMP DEFAULT NOW(),
    updated_at          TIMESTAMP DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_alerts_status     ON alerts(org_id, status);
CREATE INDEX IF NOT EXISTS idx_alerts_risk       ON alerts(org_id, risk_level);
CREATE INDEX IF NOT EXISTS idx_alerts_assigned   ON alerts(assigned_to, status);
CREATE INDEX IF NOT EXISTS idx_alerts_customer   ON alerts(customer_id);
CREATE INDEX IF NOT EXISTS idx_alerts_unassigned ON alerts(org_id, created_at)
    WHERE status = 'UNASSIGNED';

-- ── 10. SAR_CANDIDATES ────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS sar_candidates (
    id              UUID    PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          UUID    NOT NULL REFERENCES organisations(id),
    alert_id        UUID    NOT NULL REFERENCES alerts(id),
    transaction_id  UUID    NOT NULL,
    customer_id     UUID    REFERENCES customers(id),
    sar_code        VARCHAR(100) NOT NULL,
    risk_score      NUMERIC(5,2),
    risk_flags      TEXT[],
    ai_narrative    TEXT,
    final_narrative TEXT,
    reviewed_by     UUID    REFERENCES users(id),
    reviewed_at     TIMESTAMP,
    status          VARCHAR(50) NOT NULL DEFAULT 'PENDING',
    dismissed_reason TEXT,
    created_at      TIMESTAMP DEFAULT NOW(),
    updated_at      TIMESTAMP DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_sar_status ON sar_candidates(org_id, status);
CREATE INDEX IF NOT EXISTS idx_sar_alert  ON sar_candidates(alert_id);

-- ── 11. GOAML_SUBMISSIONS ─────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS goaml_submissions (
    id               UUID    PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id           UUID    NOT NULL REFERENCES organisations(id),
    sar_candidate_id UUID    REFERENCES sar_candidates(id),
    report_type      VARCHAR(50) NOT NULL,
    xml_payload      TEXT,
    fiu_reference    VARCHAR(255),
    status           VARCHAR(50) NOT NULL DEFAULT 'DRAFT',
    rejection_reason TEXT,
    submitted_by     UUID    REFERENCES users(id),
    submitted_at     TIMESTAMP,
    accepted_at      TIMESTAMP,
    created_at       TIMESTAMP DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_goaml_org ON goaml_submissions(org_id, status);
CREATE INDEX IF NOT EXISTS idx_goaml_fiu ON goaml_submissions(fiu_reference);

ALTER TABLE alerts ADD CONSTRAINT fk_goaml
    FOREIGN KEY (goaml_submission_id) REFERENCES goaml_submissions(id);

-- ── 12. CASES ─────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS cases (
    id           UUID    PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id       UUID    NOT NULL REFERENCES organisations(id),
    customer_id  UUID    REFERENCES customers(id),
    case_number  VARCHAR(100) NOT NULL,
    title        VARCHAR(255) NOT NULL,
    description  TEXT,
    severity     VARCHAR(20) DEFAULT 'MEDIUM',
    status       VARCHAR(50) DEFAULT 'OPEN',
    assigned_to  UUID    REFERENCES users(id),
    resolution   TEXT,
    closed_at    TIMESTAMP,
    created_at   TIMESTAMP DEFAULT NOW(),
    updated_at   TIMESTAMP DEFAULT NOW(),
    UNIQUE(org_id, case_number)
);
CREATE INDEX IF NOT EXISTS idx_cases_org  ON cases(org_id, status);
CREATE INDEX IF NOT EXISTS idx_cases_cust ON cases(customer_id);

-- ── 13. CASE_ALERTS ───────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS case_alerts (
    case_id    UUID NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    alert_id   UUID NOT NULL REFERENCES alerts(id),
    added_at   TIMESTAMP DEFAULT NOW(),
    PRIMARY KEY (case_id, alert_id)
);

-- ── 14. CASE_NOTES ────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS case_notes (
    id          UUID    PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id      UUID    NOT NULL REFERENCES organisations(id),
    case_id     UUID    NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    user_id     UUID    NOT NULL REFERENCES users(id),
    note_text   TEXT    NOT NULL,
    note_type   VARCHAR(50) DEFAULT 'GENERAL',
    created_at  TIMESTAMP DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_notes_case ON case_notes(case_id);

-- ── 15. ATTACHMENTS ───────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS attachments (
    id              UUID    PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          UUID    NOT NULL REFERENCES organisations(id),
    entity_type     VARCHAR(50)  NOT NULL,
    entity_id       UUID         NOT NULL,
    uploaded_by     UUID         NOT NULL REFERENCES users(id),
    file_name       VARCHAR(500) NOT NULL,
    file_size_bytes BIGINT,
    s3_key          TEXT    NOT NULL,
    s3_bucket       VARCHAR(255) NOT NULL,
    created_at      TIMESTAMP DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_attach ON attachments(entity_type, entity_id);

-- ── 16. AUDIT_LOGS (partitioned by month) ────────────────────────────────────
CREATE TABLE IF NOT EXISTS audit_logs (
    id             UUID    NOT NULL DEFAULT gen_random_uuid(),
    created_at     TIMESTAMP NOT NULL DEFAULT NOW(),
    org_id         UUID    NOT NULL REFERENCES organisations(id),
    user_id        UUID    REFERENCES users(id),
    action         VARCHAR(255) NOT NULL,
    action_result  VARCHAR(20) DEFAULT 'SUCCESS',
    entity_type    VARCHAR(100),
    entity_id      UUID,
    before_data    JSONB,
    after_data     JSONB,
    request_id     VARCHAR(255),
    ip_address     VARCHAR(45),
    PRIMARY KEY (id, created_at)
) PARTITION BY RANGE (created_at);

CREATE TABLE IF NOT EXISTS audit_logs_2026_04 PARTITION OF audit_logs
    FOR VALUES FROM ('2026-04-01') TO ('2026-05-01');
CREATE TABLE IF NOT EXISTS audit_logs_2026_05 PARTITION OF audit_logs
    FOR VALUES FROM ('2026-05-01') TO ('2026-06-01');
CREATE TABLE IF NOT EXISTS audit_logs_2026_06 PARTITION OF audit_logs
    FOR VALUES FROM ('2026-06-01') TO ('2026-07-01');
CREATE TABLE IF NOT EXISTS audit_logs_2026_07 PARTITION OF audit_logs
    FOR VALUES FROM ('2026-07-01') TO ('2026-08-01');
CREATE TABLE IF NOT EXISTS audit_logs_2026_08 PARTITION OF audit_logs
    FOR VALUES FROM ('2026-08-01') TO ('2026-09-01');
CREATE TABLE IF NOT EXISTS audit_logs_2026_09 PARTITION OF audit_logs
    FOR VALUES FROM ('2026-09-01') TO ('2026-10-01');
CREATE TABLE IF NOT EXISTS audit_logs_2026_10 PARTITION OF audit_logs
    FOR VALUES FROM ('2026-10-01') TO ('2026-11-01');
CREATE TABLE IF NOT EXISTS audit_logs_2026_11 PARTITION OF audit_logs
    FOR VALUES FROM ('2026-11-01') TO ('2026-12-01');
CREATE TABLE IF NOT EXISTS audit_logs_2026_12 PARTITION OF audit_logs
    FOR VALUES FROM ('2026-12-01') TO ('2027-01-01');

CREATE INDEX IF NOT EXISTS idx_audit_org  ON audit_logs(org_id, created_at);
CREATE INDEX IF NOT EXISTS idx_audit_user ON audit_logs(user_id, created_at);
    """)


def downgrade() -> None:
    op.execute("""
        DROP TABLE IF EXISTS audit_logs CASCADE;
        DROP TABLE IF EXISTS attachments CASCADE;
        DROP TABLE IF EXISTS case_notes CASCADE;
        DROP TABLE IF EXISTS case_alerts CASCADE;
        DROP TABLE IF EXISTS cases CASCADE;
        DROP TABLE IF EXISTS goaml_submissions CASCADE;
        DROP TABLE IF EXISTS sar_candidates CASCADE;
        DROP TABLE IF EXISTS alerts CASCADE;
        DROP TABLE IF EXISTS sanctions_matches CASCADE;
        DROP TABLE IF EXISTS rule_engine_hits CASCADE;
        DROP TABLE IF EXISTS risk_scores CASCADE;
        DROP TABLE IF EXISTS transactions CASCADE;
        DROP TABLE IF EXISTS ingestion_sessions CASCADE;
        DROP TABLE IF EXISTS customers CASCADE;
        DROP TABLE IF EXISTS users CASCADE;
        DROP TABLE IF EXISTS organisations CASCADE;
    """)

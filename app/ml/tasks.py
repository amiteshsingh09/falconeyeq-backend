"""
Celery scoring task — runs the full ML pipeline for each transaction.
"""
import asyncio
import json

from app.celery_app import celery_app


@celery_app.task(bind=True, max_retries=3, name="app.ml.tasks.score_transaction")
def score_transaction(self, transaction_id: str, org_id: str):
    try:
        asyncio.run(_score_async(transaction_id, org_id))
    except Exception as exc:
        self.retry(exc=exc, countdown=60)


@celery_app.task(bind=True, max_retries=3, name="app.ml.tasks.score_batch")
def score_batch(self, transaction_ids: list[str], org_id: str):
    for txn_id in transaction_ids:
        try:
            asyncio.run(_score_async(txn_id, org_id))
        except Exception:
            pass


async def _score_async(transaction_id: str, org_id: str) -> None:
    import asyncpg
    from app.config import settings
    from app.ml.features import compute_features
    from app.ml.predict import score_features
    from app.ml.explain import generate_shap
    from app.ml.zscore import calculate_zscore
    from app.rules.engine import run_rule_engine

    dsn = settings.DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://")
    conn: asyncpg.Connection = await asyncpg.connect(dsn)

    try:
        # 1. Fetch transaction
        txn = await conn.fetchrow(
            "SELECT * FROM transactions WHERE id = $1 AND org_id = $2",
            transaction_id, org_id,
        )
        if not txn:
            return

        txn_dict = dict(txn)

        # 2. Fetch customer history (last 200 txns from same sender)
        history_rows = await conn.fetch(
            """
            SELECT settlement_amount, date_created, receiver_customer_id,
                   receiver_first_name, receiver_last_name, funding_source
            FROM transactions
            WHERE sender_customer_id = $1 AND id != $2
            ORDER BY date_created DESC
            LIMIT 200
            """,
            txn_dict.get("sender_customer_id"),
            transaction_id,
        )
        history = [dict(r) for r in history_rows]

        # Enrich with PEP flags from customer record
        if txn_dict.get("sender_customer_id"):
            cust = await conn.fetchrow(
                "SELECT is_pep, is_sanctioned, is_fatf FROM customers WHERE id = $1",
                txn_dict["sender_customer_id"],
            )
            if cust:
                txn_dict["sender_is_pep"] = cust["is_pep"]

        # 3. Run rule engine (uses a temporary sync DB connection shim)
        rule_hits = await _run_rules_with_conn(txn_dict, history, conn, org_id)

        # 4. Compute features
        features = compute_features(txn_dict, history, rule_hits)

        # 5. Z-score
        z_score = calculate_zscore(float(txn_dict["settlement_amount"]), history)

        # 6. Score
        risk_score, xgb_prob, if_score = score_features(features)

        # 7. Risk level
        org_row = await conn.fetchrow(
            "SELECT risk_threshold_high, risk_threshold_medium FROM organisations WHERE id = $1",
            org_id,
        )
        thresh_high = org_row["risk_threshold_high"] if org_row else 70
        thresh_med = org_row["risk_threshold_medium"] if org_row else 40

        if risk_score >= thresh_high:
            risk_level = "HIGH"
        elif risk_score >= thresh_med:
            risk_level = "MEDIUM"
        else:
            risk_level = "LOW"

        # 8. SHAP
        shap_output = generate_shap(features)

        # 9. Save risk_scores row
        await conn.execute(
            """
            INSERT INTO risk_scores
                (org_id, transaction_id, risk_score, risk_level, z_score,
                 ml_version, risk_flags, flag_count, shap_output, feature_values)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9::jsonb, $10::jsonb)
            ON CONFLICT (transaction_id) DO UPDATE SET
                risk_score = EXCLUDED.risk_score,
                risk_level = EXCLUDED.risk_level,
                z_score    = EXCLUDED.z_score,
                shap_output= EXCLUDED.shap_output,
                calculated_at = NOW()
            """,
            org_id, transaction_id, risk_score, risk_level, z_score,
            "xgboost-v2.3",
            [h["rule_name"] for h in rule_hits],
            len(rule_hits),
            json.dumps(shap_output),
            json.dumps(dict(enumerate(features))),
        )

        # Determine cross-border
        is_cross_border = (
            txn_dict.get("sender_country", "") != txn_dict.get("receiver_country", "")
        )

        # 10. Update transaction
        await conn.execute(
            """
            UPDATE transactions SET
                risk_score         = $1,
                risk_level         = $2,
                z_score            = $3,
                risk_flags         = $4,
                flag_count         = $5,
                is_cross_border    = $6,
                risk_calculated_at = NOW()
            WHERE id = $7
            """,
            risk_score, risk_level, z_score,
            [h["rule_name"] for h in rule_hits],
            len(rule_hits),
            is_cross_border,
            transaction_id,
        )

        # 11. Create alert if HIGH or MEDIUM
        if risk_level in ("HIGH", "MEDIUM"):
            await _create_alert(txn_dict, risk_score, risk_level, rule_hits, z_score, conn, org_id)

    finally:
        await conn.close()


async def _run_rules_with_conn(
    txn_dict: dict,
    history: list[dict],
    conn,
    org_id: str,
) -> list[dict]:
    """Run rule engine using asyncpg connection directly."""
    from app.rules.rule_list import (
        check_structuring, check_high_velocity, check_sanctions,
        check_round_number, check_new_payee, check_high_risk_country,
        check_odd_hours, check_rapid_succession, check_pep,
        check_dormant_spike, check_back_to_back, check_split_transaction,
        check_cash_heavy,
    )

    checks = [
        check_structuring, check_high_velocity, check_sanctions,
        check_round_number, check_new_payee, check_high_risk_country,
        check_odd_hours, check_rapid_succession, check_pep,
        check_dormant_spike, check_back_to_back, check_split_transaction,
        check_cash_heavy,
    ]

    hits = []
    for check in checks:
        try:
            result = await check(txn_dict, history)
            if result:
                hits.append(result)
        except Exception:
            pass

    for hit in hits:
        await conn.execute(
            """
            INSERT INTO rule_engine_hits
                (org_id, transaction_id, rule_id, rule_name,
                 threshold_value, actual_value, description, severity)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
            """,
            org_id, txn_dict["id"],
            hit["rule_id"], hit["rule_name"],
            hit.get("threshold_value"), hit.get("actual_value"),
            hit.get("description"), hit.get("severity", "MEDIUM"),
        )

    return hits


async def _create_alert(
    txn: dict,
    risk_score: float,
    risk_level: str,
    rule_hits: list[dict],
    z_score: float,
    conn,
    org_id: str,
) -> None:
    import uuid

    alert_code = f"AML-{risk_level[:3]}-{str(txn['id'])[:8].upper()}"
    await conn.execute(
        """
        INSERT INTO alerts
            (org_id, transaction_id, customer_id, alert_code,
             risk_score, risk_level, z_score, risk_flags, flag_count, status)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, 'UNASSIGNED')
        ON CONFLICT DO NOTHING
        """,
        org_id, txn["id"], txn.get("sender_customer_id"), alert_code,
        risk_score, risk_level, z_score,
        [h["rule_name"] for h in rule_hits],
        len(rule_hits),
    )

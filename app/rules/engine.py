from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.rules.rule_list import (
    check_structuring,
    check_high_velocity,
    check_sanctions,
    check_round_number,
    check_new_payee,
    check_high_risk_country,
    check_odd_hours,
    check_rapid_succession,
    check_pep,
    check_dormant_spike,
    check_back_to_back,
    check_split_transaction,
    check_cash_heavy,
)

RULE_CHECKS = [
    check_structuring,
    check_high_velocity,
    check_sanctions,
    check_round_number,
    check_new_payee,
    check_high_risk_country,
    check_odd_hours,
    check_rapid_succession,
    check_pep,
    check_dormant_spike,
    check_back_to_back,
    check_split_transaction,
    check_cash_heavy,
]


async def run_rule_engine(
    transaction: dict,
    customer_history: list[dict],
    db: AsyncSession,
) -> list[dict]:
    hits: list[dict] = []

    for check in RULE_CHECKS:
        try:
            result = await check(transaction, customer_history)
            if result:
                hits.append(result)
        except Exception:
            pass  # Individual rule failure must not abort the pipeline

    if hits:
        await _store_rule_hits(str(transaction["id"]), str(transaction["org_id"]), hits, db)

    return hits


async def _store_rule_hits(
    transaction_id: str,
    org_id: str,
    hits: list[dict],
    db: AsyncSession,
) -> None:
    for hit in hits:
        await db.execute(
            text("""
                INSERT INTO rule_engine_hits
                    (org_id, transaction_id, rule_id, rule_name,
                     threshold_value, actual_value, description, severity)
                VALUES
                    (:org_id, :txn_id, :rule_id, :rule_name,
                     :threshold, :actual, :desc, :severity)
            """),
            {
                "org_id": org_id,
                "txn_id": transaction_id,
                "rule_id": hit["rule_id"],
                "rule_name": hit["rule_name"],
                "threshold": hit.get("threshold_value"),
                "actual": hit.get("actual_value"),
                "desc": hit.get("description"),
                "severity": hit.get("severity", "MEDIUM"),
            },
        )
    await db.commit()

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def list_transactions(
    org_id: str,
    db: AsyncSession,
    *,
    risk_level: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    country: str | None = None,
    score_min: float | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[dict], int]:
    filters = ["t.org_id = :org_id"]
    params: dict = {"org_id": org_id, "limit": limit, "offset": offset}

    if risk_level:
        filters.append("t.risk_level = :risk_level")
        params["risk_level"] = risk_level
    if date_from:
        filters.append("t.date_created >= :date_from")
        params["date_from"] = date_from
    if date_to:
        filters.append("t.date_created <= :date_to")
        params["date_to"] = date_to
    if country:
        filters.append("(t.sender_country = :country OR t.receiver_country = :country)")
        params["country"] = country
    if score_min is not None:
        filters.append("t.risk_score >= :score_min")
        params["score_min"] = score_min

    where = " AND ".join(filters)
    result = await db.execute(
        text(f"""
            SELECT t.*, COUNT(*) OVER() AS total
            FROM transactions t
            WHERE {where}
            ORDER BY t.date_created DESC
            LIMIT :limit OFFSET :offset
        """),
        params,
    )
    rows = result.mappings().all()
    total = int(rows[0]["total"]) if rows else 0
    return [dict(r) for r in rows], total


async def get_transaction(txn_id: str, org_id: str, db: AsyncSession) -> dict | None:
    result = await db.execute(
        text("""
            SELECT
                t.*,
                rs.shap_output,
                rs.feature_values,
                rs.ml_version
            FROM transactions t
            LEFT JOIN risk_scores rs ON rs.transaction_id = t.id
            WHERE t.id = :id AND t.org_id = :org_id
        """),
        {"id": txn_id, "org_id": org_id},
    )
    row = result.mappings().first()
    if not row:
        return None

    txn = dict(row)

    # Fetch rule hits
    rh_result = await db.execute(
        text("""
            SELECT rule_id, rule_name, description, severity, actual_value, threshold_value
            FROM rule_engine_hits
            WHERE transaction_id = :id
            ORDER BY severity DESC
        """),
        {"id": txn_id},
    )
    txn["rule_hits"] = [dict(r) for r in rh_result.mappings().all()]
    return txn


async def get_transactions_by_customer(
    customer_id: str,
    org_id: str,
    db: AsyncSession,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[dict], int]:
    result = await db.execute(
        text("""
            SELECT
                t.id, t.reference, t.date_created,
                t.settlement_amount, t.settlement_currency,
                t.merchant_name,
                t.receiver_first_name || ' ' || COALESCE(t.receiver_last_name, '') AS receiver,
                t.receiver_country,
                t.risk_level, t.risk_score, t.risk_flags,
                t.is_fatf, t.is_cross_border,
                EXISTS(SELECT 1 FROM alerts a WHERE a.transaction_id = t.id) AS has_alert,
                COUNT(*) OVER() AS total
            FROM transactions t
            WHERE t.sender_customer_id = :cid
              AND t.org_id = :org_id
            ORDER BY t.date_created DESC
            LIMIT :limit OFFSET :offset
        """),
        {"cid": customer_id, "org_id": org_id, "limit": limit, "offset": offset},
    )
    rows = result.mappings().all()
    total = int(rows[0]["total"]) if rows else 0
    return [dict(r) for r in rows], total


async def get_pending_transactions(
    org_id: str, db: AsyncSession, limit: int = 50, offset: int = 0
) -> tuple[list[dict], int]:
    result = await db.execute(
        text("""
            SELECT *, COUNT(*) OVER() AS total
            FROM transactions
            WHERE org_id = :org_id AND risk_calculated_at IS NULL
            ORDER BY created_at ASC
            LIMIT :limit OFFSET :offset
        """),
        {"org_id": org_id, "limit": limit, "offset": offset},
    )
    rows = result.mappings().all()
    total = int(rows[0]["total"]) if rows else 0
    return [dict(r) for r in rows], total

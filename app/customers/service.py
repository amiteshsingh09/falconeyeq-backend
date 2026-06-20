from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def search_customers(
    org_id: str,
    db: AsyncSession,
    *,
    name: str | None = None,
    country: str | None = None,
    risk_level: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[dict], int]:
    filters = ["org_id = :org_id"]
    params: dict = {"org_id": org_id, "limit": limit, "offset": offset}

    if name:
        filters.append("(first_name ILIKE :name OR last_name ILIKE :name)")
        params["name"] = f"%{name}%"
    if country:
        filters.append("country = :country")
        params["country"] = country
    if risk_level:
        filters.append("risk_level = :risk_level")
        params["risk_level"] = risk_level

    where = " AND ".join(filters)
    result = await db.execute(
        text(f"""
            SELECT *, COUNT(*) OVER() AS total
            FROM customers
            WHERE {where}
            ORDER BY last_name, first_name
            LIMIT :limit OFFSET :offset
        """),
        params,
    )
    rows = result.mappings().all()
    total = int(rows[0]["total"]) if rows else 0
    return [dict(r) for r in rows], total


async def get_customer(customer_id: str, org_id: str, db: AsyncSession) -> dict | None:
    result = await db.execute(
        text("SELECT * FROM customers WHERE id = :id AND org_id = :org_id"),
        {"id": customer_id, "org_id": org_id},
    )
    row = result.mappings().first()
    return dict(row) if row else None


async def get_customer_summary(
    customer_id: str, org_id: str, db: AsyncSession
) -> dict | None:
    customer = await get_customer(customer_id, org_id, db)
    if not customer:
        return None

    # Aggregated risk summary
    agg = await db.execute(
        text("""
            SELECT
                COUNT(*) AS txn_count,
                COUNT(*) FILTER (WHERE risk_level = 'HIGH')   AS high_count,
                COUNT(*) FILTER (WHERE risk_level = 'MEDIUM') AS medium_count,
                ROUND(AVG(risk_score)::numeric, 2)            AS avg_risk_score,
                SUM(settlement_amount)                        AS total_volume,
                MAX(date_created)                             AS last_txn_at
            FROM transactions
            WHERE sender_customer_id = :cid AND org_id = :org_id
        """),
        {"cid": customer_id, "org_id": org_id},
    )
    stats = dict(agg.mappings().first() or {})
    customer["stats"] = stats
    return customer


async def get_customer_alerts(
    customer_id: str, org_id: str, db: AsyncSession, limit: int = 20
) -> list[dict]:
    result = await db.execute(
        text("""
            SELECT a.id, a.alert_code, a.risk_score, a.risk_level,
                   a.status, a.resolution, a.created_at
            FROM alerts a
            WHERE a.customer_id = :cid AND a.org_id = :org_id
            ORDER BY a.created_at DESC
            LIMIT :limit
        """),
        {"cid": customer_id, "org_id": org_id, "limit": limit},
    )
    return [dict(r) for r in result.mappings().all()]

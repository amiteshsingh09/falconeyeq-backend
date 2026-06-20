from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.redis import cache_get, cache_set


async def get_summary(org_id: str, db: AsyncSession) -> dict:
    cache_key = f"dashboard:summary:{org_id}"
    cached = await cache_get(cache_key)
    if cached:
        return cached

    result = await db.execute(
        text("""
            SELECT
                COUNT(*) FILTER (WHERE a.risk_level = 'HIGH')   AS high_count,
                COUNT(*) FILTER (WHERE a.risk_level = 'MEDIUM') AS medium_count,
                COUNT(*) FILTER (WHERE a.risk_level = 'LOW')    AS low_count,
                COUNT(*) FILTER (WHERE a.status = 'UNASSIGNED') AS unassigned_count,
                COUNT(*) FILTER (WHERE a.status = 'IN_PROGRESS') AS in_progress_count,
                ROUND(AVG(a.risk_score)::numeric, 1)            AS avg_risk_score,
                SUM(t.settlement_amount)                        AS total_volume
            FROM alerts a
            JOIN transactions t ON t.id = a.transaction_id
            WHERE t.org_id = :org_id
              AND t.date_created >= NOW() - INTERVAL '30 days'
        """),
        {"org_id": org_id},
    )
    row = result.mappings().first()
    data = dict(row) if row else {}

    # Open cases count
    cases_result = await db.execute(
        text("SELECT COUNT(*) AS open_cases FROM cases WHERE org_id = :org_id AND status = 'OPEN'"),
        {"org_id": org_id},
    )
    data["open_cases"] = cases_result.scalar() or 0

    # Convert Decimal to float for JSON serialization
    for key in ("avg_risk_score", "total_volume"):
        if data.get(key) is not None:
            data[key] = float(data[key])

    await cache_set(cache_key, data, ttl=60)
    return data


async def get_performance(org_id: str, db: AsyncSession) -> list[dict]:
    result = await db.execute(
        text("""
            SELECT
                DATE(resolved_at) AS date,
                COUNT(*) AS resolved_count,
                COUNT(*) FILTER (WHERE resolution = 'FALSE_POSITIVE') AS false_positives
            FROM alerts
            WHERE org_id = :org_id
              AND resolved_at IS NOT NULL
              AND resolved_at >= NOW() - INTERVAL '30 days'
            GROUP BY DATE(resolved_at)
            ORDER BY date ASC
        """),
        {"org_id": org_id},
    )
    return [dict(r) for r in result.mappings().all()]


async def get_team_stats(org_id: str, db: AsyncSession) -> list[dict]:
    result = await db.execute(
        text("""
            SELECT
                u.id, u.name, u.initials,
                COUNT(a.id) AS total_assigned,
                COUNT(a.id) FILTER (WHERE a.status = 'IN_PROGRESS') AS in_progress,
                COUNT(a.id) FILTER (WHERE a.status = 'CLOSED')      AS closed,
                ROUND(AVG(
                    EXTRACT(EPOCH FROM (a.resolved_at - a.assigned_at)) / 3600
                )::numeric, 1) AS avg_resolution_hours
            FROM users u
            LEFT JOIN alerts a ON a.assigned_to = u.id AND a.org_id = :org_id
            WHERE u.org_id = :org_id AND u.role = 'ANALYST' AND u.is_active = TRUE
            GROUP BY u.id, u.name, u.initials
            ORDER BY total_assigned DESC
        """),
        {"org_id": org_id},
    )
    return [dict(r) for r in result.mappings().all()]


async def get_risk_trend(org_id: str, period: str, db: AsyncSession) -> list[dict]:
    if period == "weekly":
        trunc = "week"
        interval = "12 weeks"
    elif period == "monthly":
        trunc = "month"
        interval = "12 months"
    else:
        trunc = "day"
        interval = "30 days"

    result = await db.execute(
        text(f"""
            SELECT
                DATE_TRUNC('{trunc}', a.created_at) AS period,
                COUNT(*) AS alert_count,
                COUNT(*) FILTER (WHERE a.risk_level = 'HIGH')   AS high_count,
                COUNT(*) FILTER (WHERE a.risk_level = 'MEDIUM') AS medium_count
            FROM alerts a
            WHERE a.org_id = :org_id
              AND a.created_at >= NOW() - INTERVAL '{interval}'
            GROUP BY period
            ORDER BY period ASC
        """),
        {"org_id": org_id},
    )
    rows = result.mappings().all()
    return [
        {**dict(r), "period": str(r["period"])}
        for r in rows
    ]


async def get_country_risk(org_id: str, db: AsyncSession) -> list[dict]:
    result = await db.execute(
        text("""
            SELECT
                receiver_country AS country,
                COUNT(*) AS txn_count,
                COUNT(*) FILTER (WHERE risk_level = 'HIGH')   AS high_count,
                COUNT(*) FILTER (WHERE risk_level = 'MEDIUM') AS medium_count,
                ROUND(AVG(risk_score)::numeric, 1) AS avg_risk_score
            FROM transactions
            WHERE org_id = :org_id
              AND receiver_country IS NOT NULL
              AND date_created >= NOW() - INTERVAL '30 days'
            GROUP BY receiver_country
            ORDER BY high_count DESC, txn_count DESC
            LIMIT 20
        """),
        {"org_id": org_id},
    )
    return [dict(r) for r in result.mappings().all()]


async def get_rule_frequency(org_id: str, db: AsyncSession) -> list[dict]:
    result = await db.execute(
        text("""
            SELECT
                rule_id,
                rule_name,
                severity,
                COUNT(*) AS hit_count
            FROM rule_engine_hits
            WHERE org_id = :org_id
              AND fired_at >= NOW() - INTERVAL '30 days'
            GROUP BY rule_id, rule_name, severity
            ORDER BY hit_count DESC
        """),
        {"org_id": org_id},
    )
    return [dict(r) for r in result.mappings().all()]

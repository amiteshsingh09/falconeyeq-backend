from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.audit import write_audit_log
from app.common.exceptions import NotFoundException


async def get_alert_queue(
    org_id: str,
    user: dict,
    db: AsyncSession,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[dict], int]:
    is_admin = user["role"] == "ADMIN"
    params: dict = {"org_id": org_id, "limit": limit, "offset": offset}

    if is_admin:
        role_filter = ""
    else:
        role_filter = "AND (a.assigned_to = :user_id OR a.assigned_to IS NULL)"
        params["user_id"] = str(user["id"])

    result = await db.execute(
        text(f"""
            SELECT
                a.id, a.alert_code, a.risk_score, a.risk_level,
                a.risk_flags, a.flag_count, a.status, a.created_at, a.assigned_to,
                c.first_name || ' ' || COALESCE(c.last_name, '') AS customer_name,
                c.country AS customer_country,
                c.is_fatf,
                t.settlement_amount, t.settlement_currency, t.receiver_country,
                COUNT(*) OVER() AS total
            FROM alerts a
            JOIN customers c    ON c.id = a.customer_id
            JOIN transactions t ON t.id = a.transaction_id
            WHERE a.org_id = :org_id
              AND a.status != 'CLOSED'
              {role_filter}
            ORDER BY a.risk_score DESC, a.created_at ASC
            LIMIT :limit OFFSET :offset
        """),
        params,
    )
    rows = result.mappings().all()
    total = int(rows[0]["total"]) if rows else 0
    return [dict(r) for r in rows], total


async def get_unassigned_queue(
    org_id: str, db: AsyncSession, limit: int = 20, offset: int = 0
) -> tuple[list[dict], int]:
    result = await db.execute(
        text("""
            SELECT
                a.id, a.alert_code, a.risk_score, a.risk_level,
                a.risk_flags, a.flag_count, a.status, a.created_at,
                c.first_name || ' ' || COALESCE(c.last_name, '') AS customer_name,
                c.country AS customer_country,
                t.settlement_amount, t.settlement_currency,
                COUNT(*) OVER() AS total
            FROM alerts a
            JOIN customers c    ON c.id = a.customer_id
            JOIN transactions t ON t.id = a.transaction_id
            WHERE a.org_id = :org_id AND a.status = 'UNASSIGNED'
            ORDER BY a.risk_score DESC
            LIMIT :limit OFFSET :offset
        """),
        {"org_id": org_id, "limit": limit, "offset": offset},
    )
    rows = result.mappings().all()
    total = int(rows[0]["total"]) if rows else 0
    return [dict(r) for r in rows], total


async def get_alert_detail(alert_id: str, org_id: str, db: AsyncSession) -> dict | None:
    result = await db.execute(
        text("""
            SELECT
                a.id, a.alert_code, a.risk_score, a.risk_level,
                a.risk_flags, a.flag_count, a.status,
                a.analyst_notes, a.resolution, a.created_at,
                a.assigned_to, a.escalated_to, a.escalation_reason,
                t.reference, t.settlement_amount, t.settlement_currency,
                t.date_created, t.merchant_name, t.mcc,
                t.sender_first_name, t.sender_last_name, t.sender_country,
                t.receiver_first_name, t.receiver_last_name, t.receiver_country,
                t.funding_source, t.is_fatf, t.is_cross_border,
                c.first_name AS customer_first_name,
                c.last_name  AS customer_last_name,
                c.country    AS customer_country,
                c.is_pep     AS customer_is_pep,
                c.is_sanctioned AS customer_is_sanctioned,
                c.risk_level AS customer_risk_level,
                c.total_transactions AS customer_total_transactions,
                rs.shap_output, rs.feature_values, rs.z_score, rs.ml_version
            FROM alerts a
            JOIN transactions t  ON t.id = a.transaction_id
            LEFT JOIN customers c     ON c.id = a.customer_id
            LEFT JOIN risk_scores rs  ON rs.transaction_id = t.id
            WHERE a.id = :id AND a.org_id = :org_id
        """),
        {"id": alert_id, "org_id": org_id},
    )
    row = result.mappings().first()
    if not row:
        return None

    alert = dict(row)

    # Rule hits
    rh = await db.execute(
        text("""
            SELECT rule_id, rule_name, description, severity, actual_value
            FROM rule_engine_hits
            WHERE transaction_id = :txn_id
            ORDER BY severity DESC
        """),
        {"txn_id": str(row["reference"]) if row.get("reference") else alert_id},
    )
    alert["rule_hits"] = [dict(r) for r in rh.mappings().all()]
    return alert


async def assign_alert(
    alert_id: str, org_id: str, assignee_id: str, assigned_by: dict, db: AsyncSession
) -> None:
    result = await db.execute(
        text("SELECT id, status FROM alerts WHERE id = :id AND org_id = :org_id"),
        {"id": alert_id, "org_id": org_id},
    )
    alert = result.mappings().first()
    if not alert:
        raise NotFoundException("Alert not found")

    await db.execute(
        text("""
            UPDATE alerts SET
                assigned_to  = :assignee,
                assigned_by  = :by,
                assigned_at  = NOW(),
                status       = 'ASSIGNED',
                updated_at   = NOW()
            WHERE id = :id
        """),
        {"assignee": assignee_id, "by": str(assigned_by["id"]), "id": alert_id},
    )
    await write_audit_log(
        db,
        org_id=UUID(org_id),
        user_id=UUID(str(assigned_by["id"])),
        action="ALERT_ASSIGNED",
        entity_type="alert",
        entity_id=UUID(alert_id),
    )
    await db.commit()


async def claim_alert(alert_id: str, org_id: str, user: dict, db: AsyncSession) -> None:
    await assign_alert(alert_id, org_id, str(user["id"]), user, db)


async def update_alert_status(
    alert_id: str, org_id: str, status: str, user: dict, db: AsyncSession
) -> None:
    result = await db.execute(
        text("SELECT id FROM alerts WHERE id = :id AND org_id = :org_id"),
        {"id": alert_id, "org_id": org_id},
    )
    if not result.mappings().first():
        raise NotFoundException("Alert not found")

    await db.execute(
        text("UPDATE alerts SET status = :status, updated_at = NOW() WHERE id = :id"),
        {"status": status, "id": alert_id},
    )
    await write_audit_log(
        db,
        org_id=UUID(org_id),
        user_id=UUID(str(user["id"])),
        action=f"ALERT_STATUS_CHANGED_TO_{status}",
        entity_type="alert",
        entity_id=UUID(alert_id),
    )
    await db.commit()


async def escalate_alert(
    alert_id: str, org_id: str, reason: str, escalate_to_id: str | None, user: dict, db: AsyncSession
) -> str:
    from uuid import uuid4

    result = await db.execute(
        text("SELECT * FROM alerts WHERE id = :id AND org_id = :org_id"),
        {"id": alert_id, "org_id": org_id},
    )
    alert = result.mappings().first()
    if not alert:
        raise NotFoundException("Alert not found")

    await db.execute(
        text("""
            UPDATE alerts SET
                status           = 'ESCALATED',
                escalated_to     = :eto,
                escalated_at     = NOW(),
                escalation_reason= :reason,
                updated_at       = NOW()
            WHERE id = :id
        """),
        {"eto": escalate_to_id, "reason": reason, "id": alert_id},
    )

    # Auto-create SAR candidate
    sar_id = str(uuid4())
    await db.execute(
        text("""
            INSERT INTO sar_candidates
                (id, org_id, alert_id, transaction_id, customer_id,
                 sar_code, risk_score, risk_flags, status)
            VALUES
                (:id, :org_id, :alert_id, :txn_id, :cust_id,
                 :sar_code, :risk, :flags, 'PENDING')
        """),
        {
            "id": sar_id,
            "org_id": org_id,
            "alert_id": alert_id,
            "txn_id": str(alert["transaction_id"]),
            "cust_id": str(alert["customer_id"]) if alert["customer_id"] else None,
            "sar_code": f"SAR-{alert_id[:8].upper()}",
            "risk": float(alert["risk_score"]),
            "flags": list(alert["risk_flags"] or []),
        },
    )
    await write_audit_log(
        db,
        org_id=UUID(org_id),
        user_id=UUID(str(user["id"])),
        action="ALERT_ESCALATED",
        entity_type="alert",
        entity_id=UUID(alert_id),
    )
    await db.commit()
    return sar_id


async def mark_false_positive(
    alert_id: str, org_id: str, reason: str, user: dict, db: AsyncSession
) -> None:
    result = await db.execute(
        text("SELECT id FROM alerts WHERE id = :id AND org_id = :org_id"),
        {"id": alert_id, "org_id": org_id},
    )
    if not result.mappings().first():
        raise NotFoundException("Alert not found")

    await db.execute(
        text("""
            UPDATE alerts SET
                status     = 'CLOSED',
                resolution = 'FALSE_POSITIVE',
                resolved_at= NOW(),
                analyst_notes = COALESCE(analyst_notes, '') || E'\n[FP] ' || :reason,
                updated_at = NOW()
            WHERE id = :id
        """),
        {"reason": reason, "id": alert_id},
    )
    await write_audit_log(
        db,
        org_id=UUID(org_id),
        user_id=UUID(str(user["id"])),
        action="ALERT_FALSE_POSITIVE",
        entity_type="alert",
        entity_id=UUID(alert_id),
    )
    await db.commit()


async def add_note(
    alert_id: str, org_id: str, note: str, user: dict, db: AsyncSession
) -> None:
    result = await db.execute(
        text("SELECT analyst_notes FROM alerts WHERE id = :id AND org_id = :org_id"),
        {"id": alert_id, "org_id": org_id},
    )
    row = result.mappings().first()
    if not row:
        raise NotFoundException("Alert not found")

    existing = row["analyst_notes"] or ""
    updated = f"{existing}\n[{user['name']}] {note}".strip()
    await db.execute(
        text("UPDATE alerts SET analyst_notes = :notes, updated_at = NOW() WHERE id = :id"),
        {"notes": updated, "id": alert_id},
    )
    await db.commit()

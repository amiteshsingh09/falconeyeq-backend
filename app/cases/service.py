from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.audit import write_audit_log
from app.common.exceptions import NotFoundException


async def list_cases(
    org_id: str, db: AsyncSession, limit: int = 20, offset: int = 0
) -> tuple[list[dict], int]:
    result = await db.execute(
        text("""
            SELECT *, COUNT(*) OVER() AS total
            FROM cases
            WHERE org_id = :org_id
            ORDER BY created_at DESC
            LIMIT :limit OFFSET :offset
        """),
        {"org_id": org_id, "limit": limit, "offset": offset},
    )
    rows = result.mappings().all()
    total = int(rows[0]["total"]) if rows else 0
    return [dict(r) for r in rows], total


async def create_case(
    org_id: str,
    data: dict,
    user: dict,
    db: AsyncSession,
) -> dict:
    # Generate case number
    count_result = await db.execute(
        text("SELECT COUNT(*) AS c FROM cases WHERE org_id = :org_id"),
        {"org_id": org_id},
    )
    count = count_result.scalar() or 0
    case_number = f"CASE-{int(count) + 1:06d}"
    case_id = str(uuid4())

    await db.execute(
        text("""
            INSERT INTO cases
                (id, org_id, customer_id, case_number, title, description, severity, status, assigned_to)
            VALUES
                (:id, :org_id, :cust, :num, :title, :desc, :sev, 'OPEN', :assigned)
        """),
        {
            "id": case_id,
            "org_id": org_id,
            "cust": str(data.get("customer_id")) if data.get("customer_id") else None,
            "num": case_number,
            "title": data["title"],
            "desc": data.get("description"),
            "sev": data.get("severity", "MEDIUM"),
            "assigned": str(user["id"]),
        },
    )
    await write_audit_log(
        db,
        org_id=UUID(org_id),
        user_id=UUID(str(user["id"])),
        action="CASE_CREATED",
        entity_type="case",
        entity_id=UUID(case_id),
    )
    await db.commit()

    result = await db.execute(
        text("SELECT * FROM cases WHERE id = :id"), {"id": case_id}
    )
    return dict(result.mappings().first())


async def get_case(case_id: str, org_id: str, db: AsyncSession) -> dict | None:
    result = await db.execute(
        text("SELECT * FROM cases WHERE id = :id AND org_id = :org_id"),
        {"id": case_id, "org_id": org_id},
    )
    row = result.mappings().first()
    if not row:
        return None

    case = dict(row)

    # Linked alerts
    alerts_result = await db.execute(
        text("""
            SELECT a.id, a.alert_code, a.risk_level, a.risk_score, a.status, ca.added_at
            FROM case_alerts ca
            JOIN alerts a ON a.id = ca.alert_id
            WHERE ca.case_id = :case_id
        """),
        {"case_id": case_id},
    )
    case["alerts"] = [dict(r) for r in alerts_result.mappings().all()]

    # Notes
    notes_result = await db.execute(
        text("""
            SELECT cn.*, u.name AS user_name
            FROM case_notes cn
            JOIN users u ON u.id = cn.user_id
            WHERE cn.case_id = :case_id
            ORDER BY cn.created_at ASC
        """),
        {"case_id": case_id},
    )
    case["notes"] = [dict(r) for r in notes_result.mappings().all()]
    return case


async def update_case(
    case_id: str, org_id: str, data: dict, user: dict, db: AsyncSession
) -> dict:
    result = await db.execute(
        text("SELECT * FROM cases WHERE id = :id AND org_id = :org_id"),
        {"id": case_id, "org_id": org_id},
    )
    existing = result.mappings().first()
    if not existing:
        raise NotFoundException("Case not found")

    sets = []
    params: dict = {"id": case_id}
    for field in ("title", "description", "severity", "status", "assigned_to", "resolution"):
        if field in data and data[field] is not None:
            sets.append(f"{field} = :{field}")
            params[field] = str(data[field]) if field == "assigned_to" else data[field]

    if not sets:
        return dict(existing)

    if data.get("status") == "CLOSED":
        sets.append("closed_at = NOW()")

    sets.append("updated_at = NOW()")
    await db.execute(
        text(f"UPDATE cases SET {', '.join(sets)} WHERE id = :id"), params
    )
    await write_audit_log(
        db,
        org_id=UUID(org_id),
        user_id=UUID(str(user["id"])),
        action="CASE_UPDATED",
        entity_type="case",
        entity_id=UUID(case_id),
    )
    await db.commit()

    updated = await db.execute(
        text("SELECT * FROM cases WHERE id = :id"), {"id": case_id}
    )
    return dict(updated.mappings().first())


async def add_case_note(
    case_id: str, org_id: str, note_text: str, note_type: str, user: dict, db: AsyncSession
) -> dict:
    result = await db.execute(
        text("SELECT id FROM cases WHERE id = :id AND org_id = :org_id"),
        {"id": case_id, "org_id": org_id},
    )
    if not result.mappings().first():
        raise NotFoundException("Case not found")

    note_id = str(uuid4())
    await db.execute(
        text("""
            INSERT INTO case_notes (id, org_id, case_id, user_id, note_text, note_type)
            VALUES (:id, :org_id, :case_id, :user_id, :text, :type)
        """),
        {
            "id": note_id,
            "org_id": org_id,
            "case_id": case_id,
            "user_id": str(user["id"]),
            "text": note_text,
            "type": note_type,
        },
    )
    await db.commit()

    result2 = await db.execute(
        text("SELECT * FROM case_notes WHERE id = :id"), {"id": note_id}
    )
    return dict(result2.mappings().first())


async def add_alert_to_case(
    case_id: str, org_id: str, alert_id: str, db: AsyncSession
) -> None:
    result = await db.execute(
        text("SELECT id FROM cases WHERE id = :id AND org_id = :org_id"),
        {"id": case_id, "org_id": org_id},
    )
    if not result.mappings().first():
        raise NotFoundException("Case not found")

    await db.execute(
        text("""
            INSERT INTO case_alerts (case_id, alert_id)
            VALUES (:case_id, :alert_id)
            ON CONFLICT DO NOTHING
        """),
        {"case_id": case_id, "alert_id": alert_id},
    )
    await db.commit()

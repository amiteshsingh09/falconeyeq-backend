from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.service import hash_password
from app.common.audit import write_audit_log
from app.common.exceptions import ConflictException, NotFoundException


async def list_users(org_id: str, db: AsyncSession) -> list[dict]:
    result = await db.execute(
        text("""
            SELECT
                u.id, u.email, u.name, u.initials, u.role,
                u.mfa_enabled, u.is_active, u.last_login, u.created_at,
                COUNT(a.id) AS assigned_alerts
            FROM users u
            LEFT JOIN alerts a ON a.assigned_to = u.id AND a.org_id = :org_id
            WHERE u.org_id = :org_id
            GROUP BY u.id
            ORDER BY u.name
        """),
        {"org_id": org_id},
    )
    return [dict(r) for r in result.mappings().all()]


async def create_user(org_id: str, data: dict, creator: dict, db: AsyncSession) -> dict:
    # Check email uniqueness within org
    exists = await db.execute(
        text("SELECT id FROM users WHERE org_id = :org_id AND email = :email"),
        {"org_id": org_id, "email": data["email"]},
    )
    if exists.mappings().first():
        raise ConflictException("Email already registered in this organisation")

    user_id = str(uuid4())
    initials = "".join(w[0].upper() for w in data["name"].split()[:2])

    await db.execute(
        text("""
            INSERT INTO users
                (id, org_id, email, hashed_password, name, initials, role)
            VALUES
                (:id, :org_id, :email, :pw, :name, :initials, :role)
        """),
        {
            "id": user_id,
            "org_id": org_id,
            "email": data["email"],
            "pw": hash_password(data["password"]),
            "name": data["name"],
            "initials": initials,
            "role": data.get("role", "ANALYST"),
        },
    )
    await write_audit_log(
        db,
        org_id=UUID(org_id),
        user_id=UUID(str(creator["id"])),
        action="USER_CREATED",
        entity_type="user",
        entity_id=UUID(user_id),
    )
    await db.commit()

    result = await db.execute(
        text("SELECT id, org_id, email, name, initials, role, is_active, created_at FROM users WHERE id = :id"),
        {"id": user_id},
    )
    return dict(result.mappings().first())


async def update_user(
    user_id: str, org_id: str, data: dict, actor: dict, db: AsyncSession
) -> dict:
    result = await db.execute(
        text("SELECT id FROM users WHERE id = :id AND org_id = :org_id"),
        {"id": user_id, "org_id": org_id},
    )
    if not result.mappings().first():
        raise NotFoundException("User not found")

    sets = []
    params: dict = {"id": user_id}
    for field in ("role", "is_active"):
        if field in data and data[field] is not None:
            sets.append(f"{field} = :{field}")
            params[field] = data[field]

    if not sets:
        raise ValueError("No fields to update")

    sets.append("updated_at = NOW()")
    await db.execute(
        text(f"UPDATE users SET {', '.join(sets)} WHERE id = :id"), params
    )
    await write_audit_log(
        db,
        org_id=UUID(org_id),
        user_id=UUID(str(actor["id"])),
        action="USER_UPDATED",
        entity_type="user",
        entity_id=UUID(user_id),
    )
    await db.commit()

    updated = await db.execute(
        text("SELECT id, org_id, email, name, initials, role, is_active, created_at FROM users WHERE id = :id"),
        {"id": user_id},
    )
    return dict(updated.mappings().first())


async def get_audit_logs(
    org_id: str,
    db: AsyncSession,
    *,
    user_id: str | None = None,
    action: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict], int]:
    filters = ["al.org_id = :org_id"]
    params: dict = {"org_id": org_id, "limit": limit, "offset": offset}

    if user_id:
        filters.append("al.user_id = :user_id")
        params["user_id"] = user_id
    if action:
        filters.append("al.action ILIKE :action")
        params["action"] = f"%{action}%"
    if date_from:
        filters.append("al.created_at >= :date_from")
        params["date_from"] = date_from
    if date_to:
        filters.append("al.created_at <= :date_to")
        params["date_to"] = date_to

    where = " AND ".join(filters)
    result = await db.execute(
        text(f"""
            SELECT
                al.id, al.created_at, al.user_id, al.action, al.action_result,
                al.entity_type, al.entity_id, al.ip_address,
                u.name AS user_name,
                COUNT(*) OVER() AS total
            FROM audit_logs al
            LEFT JOIN users u ON u.id = al.user_id
            WHERE {where}
            ORDER BY al.created_at DESC
            LIMIT :limit OFFSET :offset
        """),
        params,
    )
    rows = result.mappings().all()
    total = int(rows[0]["total"]) if rows else 0
    return [dict(r) for r in rows], total


async def get_org_settings(org_id: str, db: AsyncSession) -> dict | None:
    result = await db.execute(
        text("SELECT * FROM organisations WHERE id = :id"),
        {"id": org_id},
    )
    row = result.mappings().first()
    return dict(row) if row else None


async def update_org_settings(
    org_id: str, data: dict, actor: dict, db: AsyncSession
) -> dict:
    sets = []
    params: dict = {"id": org_id}
    for field in ("risk_threshold_high", "risk_threshold_medium", "webhook_secret", "goaml_enabled"):
        if field in data and data[field] is not None:
            sets.append(f"{field} = :{field}")
            params[field] = data[field]

    if not sets:
        raise ValueError("No settings to update")

    sets.append("updated_at = NOW()")
    await db.execute(
        text(f"UPDATE organisations SET {', '.join(sets)} WHERE id = :id"), params
    )
    await write_audit_log(
        db,
        org_id=UUID(org_id),
        user_id=UUID(str(actor["id"])),
        action="ORG_SETTINGS_UPDATED",
        entity_type="organisation",
        entity_id=UUID(org_id),
    )
    await db.commit()

    return await get_org_settings(org_id, db)


async def get_usage(org_id: str, db: AsyncSession) -> dict:
    # Current month transaction count
    result = await db.execute(
        text("""
            SELECT
                COUNT(*) AS current_month_count,
                o.txn_limit_per_month
            FROM transactions t
            JOIN organisations o ON o.id = t.org_id
            WHERE t.org_id = :org_id
              AND DATE_TRUNC('month', t.date_created) = DATE_TRUNC('month', NOW())
            GROUP BY o.txn_limit_per_month
        """),
        {"org_id": org_id},
    )
    row = result.mappings().first()
    if not row:
        # No transactions yet — still return the limit
        org_result = await db.execute(
            text("SELECT txn_limit_per_month FROM organisations WHERE id = :id"),
            {"id": org_id},
        )
        org_row = org_result.mappings().first()
        return {
            "current_month_count": 0,
            "txn_limit_per_month": org_row["txn_limit_per_month"] if org_row else 50000,
            "usage_pct": 0.0,
        }

    current = int(row["current_month_count"])
    limit = int(row["txn_limit_per_month"])
    pct = round((current / limit * 100), 1) if limit > 0 else 0.0
    return {"current_month_count": current, "txn_limit_per_month": limit, "usage_pct": pct}

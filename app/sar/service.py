from uuid import UUID, uuid4

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.audit import write_audit_log
from app.common.exceptions import NotFoundException
from app.config import settings
from app.sar.claude import generate_sar_narrative
from app.sar.goaml import generate_goaml_xml


async def list_sar_candidates(
    org_id: str, db: AsyncSession, limit: int = 20, offset: int = 0
) -> tuple[list[dict], int]:
    result = await db.execute(
        text("""
            SELECT s.*, a.risk_level, a.alert_code,
                   COUNT(*) OVER() AS total
            FROM sar_candidates s
            JOIN alerts a ON a.id = s.alert_id
            WHERE s.org_id = :org_id
            ORDER BY s.created_at DESC
            LIMIT :limit OFFSET :offset
        """),
        {"org_id": org_id, "limit": limit, "offset": offset},
    )
    rows = result.mappings().all()
    total = int(rows[0]["total"]) if rows else 0
    return [dict(r) for r in rows], total


async def get_sar(sar_id: str, org_id: str, db: AsyncSession) -> dict | None:
    result = await db.execute(
        text("""
            SELECT s.*,
                   t.reference, t.settlement_amount, t.settlement_currency,
                   t.date_created, t.sender_first_name, t.sender_last_name,
                   c.first_name AS customer_first_name, c.last_name AS customer_last_name,
                   rs.shap_output
            FROM sar_candidates s
            JOIN transactions t ON t.id = s.transaction_id
            LEFT JOIN customers c ON c.id = s.customer_id
            LEFT JOIN risk_scores rs ON rs.transaction_id = t.id
            WHERE s.id = :id AND s.org_id = :org_id
        """),
        {"id": sar_id, "org_id": org_id},
    )
    row = result.mappings().first()
    return dict(row) if row else None


async def generate_narrative(sar_id: str, org_id: str, user: dict, db: AsyncSession) -> str:
    sar = await get_sar(sar_id, org_id, db)
    if not sar:
        raise NotFoundException("SAR not found")

    # Fetch full transaction + customer + rule hits
    txn_result = await db.execute(
        text("SELECT * FROM transactions WHERE id = :id"), {"id": str(sar["transaction_id"])}
    )
    txn = dict(txn_result.mappings().first() or {})

    cust = {}
    if sar.get("customer_id"):
        cust_result = await db.execute(
            text("SELECT * FROM customers WHERE id = :id"), {"id": str(sar["customer_id"])}
        )
        cust = dict(cust_result.mappings().first() or {})

    rh_result = await db.execute(
        text("SELECT * FROM rule_engine_hits WHERE transaction_id = :id"),
        {"id": str(sar["transaction_id"])},
    )
    rule_hits = [dict(r) for r in rh_result.mappings().all()]

    narrative = await generate_sar_narrative(
        txn, cust, rule_hits,
        sar.get("shap_output"),
        float(sar.get("risk_score") or 0),
        txn.get("risk_level", "HIGH"),
    )

    await db.execute(
        text("UPDATE sar_candidates SET ai_narrative = :n, updated_at = NOW() WHERE id = :id"),
        {"n": narrative, "id": sar_id},
    )
    await db.commit()
    return narrative


async def update_narrative(
    sar_id: str, org_id: str, narrative: str, db: AsyncSession
) -> None:
    result = await db.execute(
        text("SELECT id FROM sar_candidates WHERE id = :id AND org_id = :org_id"),
        {"id": sar_id, "org_id": org_id},
    )
    if not result.mappings().first():
        raise NotFoundException("SAR not found")

    await db.execute(
        text("UPDATE sar_candidates SET final_narrative = :n, updated_at = NOW() WHERE id = :id"),
        {"n": narrative, "id": sar_id},
    )
    await db.commit()


async def approve_sar(sar_id: str, org_id: str, user: dict, db: AsyncSession) -> str:
    sar = await get_sar(sar_id, org_id, db)
    if not sar:
        raise NotFoundException("SAR not found")

    submission_id = str(uuid4())
    await db.execute(
        text("""
            INSERT INTO goaml_submissions
                (id, org_id, sar_candidate_id, report_type, status, submitted_by)
            VALUES
                (:id, :org_id, :sar_id, 'STR', 'DRAFT', :by)
        """),
        {"id": submission_id, "org_id": org_id, "sar_id": sar_id, "by": str(user["id"])},
    )
    await db.execute(
        text("UPDATE sar_candidates SET status = 'APPROVED', updated_at = NOW() WHERE id = :id"),
        {"id": sar_id},
    )
    await write_audit_log(
        db,
        org_id=UUID(org_id),
        user_id=UUID(str(user["id"])),
        action="SAR_APPROVED",
        entity_type="sar_candidate",
        entity_id=UUID(sar_id),
    )
    await db.commit()
    return submission_id


async def file_sar(sar_id: str, submission_id: str, org_id: str, user: dict, db: AsyncSession) -> dict:
    sar = await get_sar(sar_id, org_id, db)
    if not sar:
        raise NotFoundException("SAR not found")

    # Fetch org details
    org_result = await db.execute(
        text("SELECT * FROM organisations WHERE id = :id"), {"id": org_id}
    )
    org = dict(org_result.mappings().first() or {})

    txn_result = await db.execute(
        text("SELECT * FROM transactions WHERE id = :id"), {"id": str(sar["transaction_id"])}
    )
    txn = dict(txn_result.mappings().first() or {})

    cust = {}
    if sar.get("customer_id"):
        cust_result = await db.execute(
            text("SELECT * FROM customers WHERE id = :id"), {"id": str(sar["customer_id"])}
        )
        cust = dict(cust_result.mappings().first() or {})

    sub_result = await db.execute(
        text("SELECT * FROM goaml_submissions WHERE id = :id"), {"id": submission_id}
    )
    sub = dict(sub_result.mappings().first() or {})

    xml_payload = generate_goaml_xml(sub, sar, txn, cust, org)

    # Store XML
    await db.execute(
        text("UPDATE goaml_submissions SET xml_payload = :xml, status = 'SUBMITTED', submitted_at = NOW() WHERE id = :id"),
        {"xml": xml_payload, "id": submission_id},
    )

    # Submit to goAML endpoint (skipped if not configured)
    fiu_reference = None
    if settings.GOAML_ENDPOINT and settings.GOAML_ORG_ID:
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.post(
                    settings.GOAML_ENDPOINT,
                    content=xml_payload.encode(),
                    headers={"Content-Type": "application/xml"},
                    auth=(settings.GOAML_ORG_ID, settings.GOAML_PASSWORD),
                )
                if resp.status_code == 200:
                    fiu_reference = resp.text.strip()[:255]
        except Exception:
            pass

    await db.execute(
        text("""
            UPDATE goaml_submissions SET
                fiu_reference = :fiu,
                status = :status,
                accepted_at = CASE WHEN :fiu IS NOT NULL THEN NOW() ELSE NULL END
            WHERE id = :id
        """),
        {"fiu": fiu_reference, "status": "ACCEPTED" if fiu_reference else "SUBMITTED", "id": submission_id},
    )
    await db.execute(
        text("UPDATE sar_candidates SET status = 'FILED', updated_at = NOW() WHERE id = :id"),
        {"id": sar_id},
    )
    await db.commit()

    return {"submission_id": submission_id, "fiu_reference": fiu_reference, "status": "FILED"}


async def dismiss_sar(
    sar_id: str, org_id: str, reason: str, user: dict, db: AsyncSession
) -> None:
    result = await db.execute(
        text("SELECT id FROM sar_candidates WHERE id = :id AND org_id = :org_id"),
        {"id": sar_id, "org_id": org_id},
    )
    if not result.mappings().first():
        raise NotFoundException("SAR not found")

    await db.execute(
        text("""
            UPDATE sar_candidates SET
                status = 'DISMISSED',
                dismissed_reason = :reason,
                updated_at = NOW()
            WHERE id = :id
        """),
        {"reason": reason, "id": sar_id},
    )
    await write_audit_log(
        db,
        org_id=UUID(org_id),
        user_id=UUID(str(user["id"])),
        action="SAR_DISMISSED",
        entity_type="sar_candidate",
        entity_id=UUID(sar_id),
    )
    await db.commit()

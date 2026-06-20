from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def write_audit_log(
    db: AsyncSession,
    *,
    org_id: UUID,
    user_id: UUID | None = None,
    action: str,
    action_result: str = "SUCCESS",
    entity_type: str | None = None,
    entity_id: UUID | None = None,
    before_data: dict | None = None,
    after_data: dict | None = None,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> None:
    import json

    await db.execute(
        text("""
            INSERT INTO audit_logs
                (org_id, user_id, action, action_result, entity_type, entity_id,
                 before_data, after_data, request_id, ip_address, created_at)
            VALUES
                (:org_id, :user_id, :action, :action_result, :entity_type, :entity_id,
                 :before_data::jsonb, :after_data::jsonb, :request_id, :ip_address, NOW())
        """),
        {
            "org_id": str(org_id),
            "user_id": str(user_id) if user_id else None,
            "action": action,
            "action_result": action_result,
            "entity_type": entity_type,
            "entity_id": str(entity_id) if entity_id else None,
            "before_data": json.dumps(before_data) if before_data else None,
            "after_data": json.dumps(after_data) if after_data else None,
            "request_id": request_id,
            "ip_address": ip_address,
        },
    )

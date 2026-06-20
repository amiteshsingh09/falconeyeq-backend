from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.alerts import service
from app.alerts.schemas import (
    AssignRequest,
    EscalateRequest,
    FalsePositiveRequest,
    NoteRequest,
    StatusUpdateRequest,
)
from app.auth.dependencies import get_current_user, require_admin, require_role
from app.common.exceptions import NotFoundException
from app.common.pagination import PaginationParams
from app.database import get_db

router = APIRouter()


@router.get("/queue")
async def alert_queue(
    pagination: PaginationParams = Depends(),
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    items, total = await service.get_alert_queue(
        str(user["org_id"]), user, db, pagination.limit, pagination.offset
    )
    return {"items": items, "total": total, "page": pagination.page, "limit": pagination.limit}


@router.get("/queue/unassigned")
async def unassigned_queue(
    pagination: PaginationParams = Depends(),
    user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    items, total = await service.get_unassigned_queue(
        str(user["org_id"]), db, pagination.limit, pagination.offset
    )
    return {"items": items, "total": total, "page": pagination.page, "limit": pagination.limit}


@router.get("/{alert_id}")
async def get_alert(
    alert_id: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    alert = await service.get_alert_detail(alert_id, str(user["org_id"]), db)
    if not alert:
        raise NotFoundException("Alert not found")
    return alert


@router.post("/{alert_id}/assign")
async def assign_alert(
    alert_id: str,
    body: AssignRequest,
    user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    await service.assign_alert(alert_id, str(user["org_id"]), str(body.user_id), user, db)
    return {"message": "Alert assigned"}


@router.post("/{alert_id}/claim")
async def claim_alert(
    alert_id: str,
    user: dict = Depends(require_role("ANALYST", "ADMIN")),
    db: AsyncSession = Depends(get_db),
):
    await service.claim_alert(alert_id, str(user["org_id"]), user, db)
    return {"message": "Alert claimed"}


@router.patch("/{alert_id}/status")
async def update_status(
    alert_id: str,
    body: StatusUpdateRequest,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await service.update_alert_status(alert_id, str(user["org_id"]), body.status, user, db)
    return {"message": "Status updated"}


@router.post("/{alert_id}/escalate")
async def escalate(
    alert_id: str,
    body: EscalateRequest,
    user: dict = Depends(require_role("ANALYST", "ADMIN")),
    db: AsyncSession = Depends(get_db),
):
    sar_id = await service.escalate_alert(
        alert_id, str(user["org_id"]), body.reason,
        str(body.user_id) if body.user_id else None, user, db
    )
    return {"message": "Alert escalated", "sar_candidate_id": sar_id}


@router.post("/{alert_id}/false-positive")
async def false_positive(
    alert_id: str,
    body: FalsePositiveRequest,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await service.mark_false_positive(alert_id, str(user["org_id"]), body.reason, user, db)
    return {"message": "Marked as false positive"}


@router.post("/{alert_id}/notes")
async def add_note(
    alert_id: str,
    body: NoteRequest,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await service.add_note(alert_id, str(user["org_id"]), body.note, user, db)
    return {"message": "Note added"}

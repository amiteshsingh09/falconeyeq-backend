from pydantic import BaseModel
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import require_admin
from app.common.exceptions import NotFoundException
from app.common.pagination import PaginationParams
from app.database import get_db
from app.sar import service

router = APIRouter()


class NarrativeUpdate(BaseModel):
    narrative: str


class DismissRequest(BaseModel):
    reason: str


@router.get("/")
async def list_sars(
    pagination: PaginationParams = Depends(),
    user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    items, total = await service.list_sar_candidates(
        str(user["org_id"]), db, pagination.limit, pagination.offset
    )
    return {"items": items, "total": total, "page": pagination.page, "limit": pagination.limit}


@router.get("/{sar_id}")
async def get_sar(
    sar_id: str,
    user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    sar = await service.get_sar(sar_id, str(user["org_id"]), db)
    if not sar:
        raise NotFoundException("SAR not found")
    return sar


@router.post("/{sar_id}/generate")
async def generate_narrative(
    sar_id: str,
    user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    narrative = await service.generate_narrative(sar_id, str(user["org_id"]), user, db)
    return {"narrative": narrative}


@router.patch("/{sar_id}/narrative")
async def update_narrative(
    sar_id: str,
    body: NarrativeUpdate,
    user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    await service.update_narrative(sar_id, str(user["org_id"]), body.narrative, db)
    return {"message": "Narrative updated"}


@router.post("/{sar_id}/approve")
async def approve_sar(
    sar_id: str,
    user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    submission_id = await service.approve_sar(sar_id, str(user["org_id"]), user, db)
    return {"message": "SAR approved", "submission_id": submission_id}


@router.post("/{sar_id}/file")
async def file_sar(
    sar_id: str,
    submission_id: str,
    user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await service.file_sar(sar_id, submission_id, str(user["org_id"]), user, db)
    return result


@router.post("/{sar_id}/dismiss")
async def dismiss_sar(
    sar_id: str,
    body: DismissRequest,
    user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    await service.dismiss_sar(sar_id, str(user["org_id"]), body.reason, user, db)
    return {"message": "SAR dismissed"}

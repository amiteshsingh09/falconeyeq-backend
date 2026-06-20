from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user, require_admin
from app.common.exceptions import NotFoundException
from app.common.pagination import PaginationParams
from app.database import get_db
from app.transactions import service

router = APIRouter()


@router.get("/")
async def list_transactions(
    risk_level: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    country: Optional[str] = Query(None),
    score_min: Optional[float] = Query(None),
    pagination: PaginationParams = Depends(),
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    items, total = await service.list_transactions(
        str(user["org_id"]),
        db,
        risk_level=risk_level,
        date_from=date_from,
        date_to=date_to,
        country=country,
        score_min=score_min,
        limit=pagination.limit,
        offset=pagination.offset,
    )
    return {"items": items, "total": total, "page": pagination.page, "limit": pagination.limit}


@router.get("/pending")
async def pending_transactions(
    pagination: PaginationParams = Depends(),
    user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    items, total = await service.get_pending_transactions(
        str(user["org_id"]), db, limit=pagination.limit, offset=pagination.offset
    )
    return {"items": items, "total": total, "page": pagination.page, "limit": pagination.limit}


@router.get("/customer/{customer_id}")
async def customer_transactions(
    customer_id: str,
    pagination: PaginationParams = Depends(),
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    items, total = await service.get_transactions_by_customer(
        customer_id, str(user["org_id"]), db,
        limit=pagination.limit, offset=pagination.offset,
    )
    return {"items": items, "total": total, "page": pagination.page, "limit": pagination.limit}


@router.get("/{txn_id}")
async def get_transaction(
    txn_id: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    txn = await service.get_transaction(txn_id, str(user["org_id"]), db)
    if not txn:
        raise NotFoundException("Transaction not found")
    return txn

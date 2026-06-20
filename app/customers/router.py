from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.common.exceptions import NotFoundException
from app.common.pagination import PaginationParams
from app.customers import service
from app.database import get_db
from app.transactions.service import get_transactions_by_customer

router = APIRouter()


@router.get("/")
async def search_customers(
    name: Optional[str] = Query(None),
    country: Optional[str] = Query(None),
    risk_level: Optional[str] = Query(None),
    pagination: PaginationParams = Depends(),
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    items, total = await service.search_customers(
        str(user["org_id"]), db,
        name=name, country=country, risk_level=risk_level,
        limit=pagination.limit, offset=pagination.offset,
    )
    return {"items": items, "total": total, "page": pagination.page, "limit": pagination.limit}


@router.get("/{customer_id}")
async def get_customer(
    customer_id: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    customer = await service.get_customer(customer_id, str(user["org_id"]), db)
    if not customer:
        raise NotFoundException("Customer not found")
    return customer


@router.get("/{customer_id}/transactions")
async def customer_transactions(
    customer_id: str,
    pagination: PaginationParams = Depends(),
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    items, total = await get_transactions_by_customer(
        customer_id, str(user["org_id"]), db,
        limit=pagination.limit, offset=pagination.offset,
    )
    return {"items": items, "total": total, "page": pagination.page, "limit": pagination.limit}


@router.get("/{customer_id}/alerts")
async def customer_alerts(
    customer_id: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    alerts = await service.get_customer_alerts(customer_id, str(user["org_id"]), db)
    return {"items": alerts}


@router.get("/{customer_id}/summary")
async def customer_summary(
    customer_id: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    summary = await service.get_customer_summary(customer_id, str(user["org_id"]), db)
    if not summary:
        raise NotFoundException("Customer not found")
    return summary

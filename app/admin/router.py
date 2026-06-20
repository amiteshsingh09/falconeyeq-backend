from typing import Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, EmailStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin import service
from app.auth.dependencies import require_admin
from app.common.pagination import PaginationParams
from app.database import get_db

router = APIRouter()


class CreateUserRequest(BaseModel):
    email: EmailStr
    password: str
    name: str
    role: str = "ANALYST"


class UpdateUserRequest(BaseModel):
    role: Optional[str] = None
    is_active: Optional[bool] = None


class UpdateSettingsRequest(BaseModel):
    risk_threshold_high: Optional[int] = None
    risk_threshold_medium: Optional[int] = None
    webhook_secret: Optional[str] = None
    goaml_enabled: Optional[bool] = None


@router.get("/users")
async def list_users(
    user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await service.list_users(str(user["org_id"]), db)


@router.post("/users", status_code=201)
async def create_user(
    body: CreateUserRequest,
    user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await service.create_user(str(user["org_id"]), body.model_dump(), user, db)


@router.patch("/users/{user_id}")
async def update_user(
    user_id: str,
    body: UpdateUserRequest,
    user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await service.update_user(
        user_id, str(user["org_id"]), body.model_dump(exclude_none=True), user, db
    )


@router.get("/audit-logs")
async def audit_logs(
    user_id: Optional[str] = Query(None),
    action: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    pagination: PaginationParams = Depends(),
    user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    items, total = await service.get_audit_logs(
        str(user["org_id"]), db,
        user_id=user_id, action=action,
        date_from=date_from, date_to=date_to,
        limit=pagination.limit, offset=pagination.offset,
    )
    return {"items": items, "total": total, "page": pagination.page, "limit": pagination.limit}


@router.get("/settings")
async def get_settings(
    user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await service.get_org_settings(str(user["org_id"]), db)


@router.patch("/settings")
async def update_settings(
    body: UpdateSettingsRequest,
    user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await service.update_org_settings(
        str(user["org_id"]), body.model_dump(exclude_none=True), user, db
    )


@router.get("/usage")
async def usage(
    user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await service.get_usage(str(user["org_id"]), db)

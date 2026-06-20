from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user, require_admin
from app.dashboard import service
from app.database import get_db

router = APIRouter()


@router.get("/summary")
async def summary(
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.get_summary(str(user["org_id"]), db)


@router.get("/performance")
async def performance(
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.get_performance(str(user["org_id"]), db)


@router.get("/team")
async def team(
    user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await service.get_team_stats(str(user["org_id"]), db)


@router.get("/risk-trend")
async def risk_trend(
    period: str = Query(default="daily", pattern="^(daily|weekly|monthly)$"),
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.get_risk_trend(str(user["org_id"]), period, db)


@router.get("/country-risk")
async def country_risk(
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.get_country_risk(str(user["org_id"]), db)


@router.get("/rule-frequency")
async def rule_frequency(
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.get_rule_frequency(str(user["org_id"]), db)

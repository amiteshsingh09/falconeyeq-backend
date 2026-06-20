from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.cases import service
from app.cases.schemas import AddAlertRequest, CaseCreate, CaseNoteCreate, CaseUpdate
from app.common.exceptions import NotFoundException
from app.common.pagination import PaginationParams
from app.database import get_db

router = APIRouter()


@router.get("/")
async def list_cases(
    pagination: PaginationParams = Depends(),
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    items, total = await service.list_cases(
        str(user["org_id"]), db, pagination.limit, pagination.offset
    )
    return {"items": items, "total": total, "page": pagination.page, "limit": pagination.limit}


@router.post("/", status_code=201)
async def create_case(
    body: CaseCreate,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.create_case(str(user["org_id"]), body.model_dump(), user, db)


@router.get("/{case_id}")
async def get_case(
    case_id: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    case = await service.get_case(case_id, str(user["org_id"]), db)
    if not case:
        raise NotFoundException("Case not found")
    return case


@router.patch("/{case_id}")
async def update_case(
    case_id: str,
    body: CaseUpdate,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.update_case(
        case_id, str(user["org_id"]), body.model_dump(exclude_none=True), user, db
    )


@router.post("/{case_id}/notes", status_code=201)
async def add_note(
    case_id: str,
    body: CaseNoteCreate,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.add_case_note(
        case_id, str(user["org_id"]), body.note_text, body.note_type, user, db
    )


@router.post("/{case_id}/alerts")
async def add_alert(
    case_id: str,
    body: AddAlertRequest,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await service.add_alert_to_case(case_id, str(user["org_id"]), str(body.alert_id), db)
    return {"message": "Alert linked to case"}

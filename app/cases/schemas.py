from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel


class CaseCreate(BaseModel):
    customer_id: Optional[UUID] = None
    title: str
    description: Optional[str] = None
    severity: str = "MEDIUM"


class CaseUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    severity: Optional[str] = None
    status: Optional[str] = None
    assigned_to: Optional[UUID] = None
    resolution: Optional[str] = None


class CaseOut(BaseModel):
    id: UUID
    org_id: UUID
    customer_id: Optional[UUID]
    case_number: str
    title: str
    description: Optional[str]
    severity: str
    status: str
    assigned_to: Optional[UUID]
    resolution: Optional[str]
    closed_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class CaseNoteCreate(BaseModel):
    note_text: str
    note_type: str = "GENERAL"


class CaseNoteOut(BaseModel):
    id: UUID
    case_id: UUID
    user_id: UUID
    note_text: str
    note_type: str
    created_at: datetime

    class Config:
        from_attributes = True


class AddAlertRequest(BaseModel):
    alert_id: UUID

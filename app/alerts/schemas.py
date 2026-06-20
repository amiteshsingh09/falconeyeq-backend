from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel


class AlertQueue(BaseModel):
    id: UUID
    alert_code: str
    risk_score: float
    risk_level: str
    risk_flags: Optional[list[str]]
    flag_count: int
    status: str
    created_at: datetime
    assigned_to: Optional[UUID]
    customer_name: Optional[str]
    customer_country: Optional[str]
    is_fatf: bool
    settlement_amount: float
    settlement_currency: str
    receiver_country: Optional[str]


class AlertDetail(BaseModel):
    id: UUID
    alert_code: str
    risk_score: float
    risk_level: str
    risk_flags: Optional[list[str]]
    flag_count: int
    status: str
    analyst_notes: Optional[str]
    resolution: Optional[str]
    created_at: datetime
    assigned_to: Optional[UUID]
    escalated_to: Optional[UUID]
    escalation_reason: Optional[str]
    # Transaction
    reference: Optional[str]
    settlement_amount: Optional[float]
    settlement_currency: Optional[str]
    date_created: Optional[datetime]
    merchant_name: Optional[str]
    mcc: Optional[str]
    sender_first_name: Optional[str]
    sender_last_name: Optional[str]
    sender_country: Optional[str]
    receiver_first_name: Optional[str]
    receiver_last_name: Optional[str]
    receiver_country: Optional[str]
    funding_source: Optional[str]
    is_cross_border: Optional[bool]
    # Customer
    customer_first_name: Optional[str]
    customer_last_name: Optional[str]
    customer_country: Optional[str]
    customer_is_pep: Optional[bool]
    customer_is_sanctioned: Optional[bool]
    customer_risk_level: Optional[str]
    customer_total_transactions: Optional[int]
    # SHAP / ML
    shap_output: Optional[dict]
    feature_values: Optional[dict]
    z_score: Optional[float]
    ml_version: Optional[str]
    # Rules
    rule_hits: Optional[list[dict]]


class AssignRequest(BaseModel):
    user_id: UUID


class StatusUpdateRequest(BaseModel):
    status: str


class EscalateRequest(BaseModel):
    reason: str
    user_id: Optional[UUID] = None


class NoteRequest(BaseModel):
    note: str


class FalsePositiveRequest(BaseModel):
    reason: str

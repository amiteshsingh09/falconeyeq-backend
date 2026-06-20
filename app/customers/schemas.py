from datetime import date, datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from pydantic import BaseModel


class CustomerOut(BaseModel):
    id: UUID
    org_id: UUID
    customer_number: Optional[str]
    first_name: Optional[str]
    last_name: Optional[str]
    nationality: Optional[str]
    country: Optional[str]
    city: Optional[str]
    card_product_type: Optional[str]
    account_currency: Optional[str]
    industry_mcc: Optional[str]
    risk_level: str
    risk_score: float
    is_fatf: bool
    is_pep: bool
    is_sanctioned: bool
    total_transactions: int
    last_transaction_at: Optional[datetime]
    created_at: datetime

    class Config:
        from_attributes = True


class CustomerDetail(CustomerOut):
    date_of_birth: Optional[date]
    phone: Optional[str]
    email: Optional[str]
    address_line: Optional[str]
    state: Optional[str]
    postal_code: Optional[str]
    employer: Optional[str]
    card_number_masked: Optional[str]

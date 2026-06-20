from datetime import datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from pydantic import BaseModel


class TransactionOut(BaseModel):
    id: UUID
    reference: str
    date_created: datetime
    settlement_amount: Decimal
    settlement_currency: str
    merchant_name: Optional[str]
    mcc: Optional[str]
    sender_first_name: Optional[str]
    sender_last_name: Optional[str]
    sender_country: Optional[str]
    receiver_first_name: Optional[str]
    receiver_last_name: Optional[str]
    receiver_country: Optional[str]
    card_product_type: Optional[str]
    funding_source: Optional[str]
    risk_score: Optional[float]
    risk_level: str
    z_score: Optional[float]
    risk_flags: Optional[list[str]]
    flag_count: int
    is_fatf: bool
    is_cross_border: bool
    risk_calculated_at: Optional[datetime]
    created_at: datetime

    class Config:
        from_attributes = True


class TransactionDetail(TransactionOut):
    cko_reference_id: Optional[str]
    retrieval_reference_id: Optional[str]
    settlement_date: Optional[datetime]
    partner_name: Optional[str]
    card_acceptor_id: Optional[str]
    statement_descriptor: Optional[str]
    sender_customer_id: Optional[UUID]
    sender_address_line: Optional[str]
    sender_city: Optional[str]
    sender_state: Optional[str]
    sender_postal: Optional[str]
    receiver_customer_id: Optional[UUID]
    receiver_address_line: Optional[str]
    receiver_city: Optional[str]
    receiver_state: Optional[str]
    receiver_postal: Optional[str]
    card_number_masked: Optional[str]
    card_first_six: Optional[str]
    card_last_four: Optional[str]
    acquirer_reference_number: Optional[str]
    network_destination: Optional[str]
    network_response_code: Optional[str]
    settled_by: Optional[str]
    institution_country: Optional[str]
    interchange_fee_amount: Optional[Decimal]
    # Joined from risk_scores
    shap_output: Optional[dict]
    feature_values: Optional[dict]
    ml_version: Optional[str]
    # Rules fired
    rule_hits: Optional[list[dict]]

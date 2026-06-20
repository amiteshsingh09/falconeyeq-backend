from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel


class TransactionRow(BaseModel):
    """
    Matches the bank's actual column names exactly (lowercase snake_case).

    Fields the bank sends that we intentionally ignore are NOT here:
    - risk_score, risk_level, z_score, risk_flags, flag_count,
      is_fatf, is_cross_border, risk_calculated_at  → computed by our ML pipeline
    - id, org_id, session_id, sender_customer_id    → generated server-side
    - created_at                                     → set by DB DEFAULT NOW()
    """

    # ── Identity ────────────────────────────────────────────────────────────
    reference: str                                       # bank's own transaction ID

    # ── Financial ───────────────────────────────────────────────────────────
    settlement_amount: Decimal
    settlement_currency: str
    settlement_date: Optional[str] = None

    # ── Merchant ────────────────────────────────────────────────────────────
    merchant_name: Optional[str] = None
    mcc: Optional[str] = None
    partner_name: Optional[str] = None
    card_acceptor_id: Optional[str] = None
    sub_merchant_id: Optional[str] = None
    statement_descriptor: Optional[str] = None

    # ── Sender ──────────────────────────────────────────────────────────────
    sender_first_name: Optional[str] = None
    sender_last_name: Optional[str] = None
    sender_address_line: Optional[str] = None
    sender_city: Optional[str] = None
    sender_state: Optional[str] = None
    sender_postal: Optional[str] = None
    sender_country: Optional[str] = None               # FIX: was SENDER_ADDRESS_COUNTRY

    # ── Receiver ────────────────────────────────────────────────────────────
    receiver_first_name: Optional[str] = None
    receiver_last_name: Optional[str] = None
    receiver_address_line: Optional[str] = None
    receiver_city: Optional[str] = None
    receiver_state: Optional[str] = None
    receiver_postal: Optional[str] = None
    receiver_country: Optional[str] = None             # FIX: was RECEIVER_ADDRESS_COUNTRY

    # ── Card (bank sends already-masked — we do NOT re-tokenize) ────────────
    card_number_masked: Optional[str] = None           # FIX: was CARD_NUMBER (full raw)
    card_expiration_masked: Optional[str] = None       # FIX: was CARD_EXPIRATION
    card_first_six: Optional[str] = None
    card_last_four: Optional[str] = None
    card_product_type: Optional[str] = None
    funding_source: Optional[str] = None

    # ── Network / Clearing ──────────────────────────────────────────────────
    cko_reference_id: Optional[str] = None
    retrieval_reference_id: Optional[str] = None
    acquirer_reference_number: Optional[str] = None
    network_destination: Optional[str] = None
    network_response_code: Optional[str] = None
    settled_by: Optional[str] = None
    institution_country: Optional[str] = None
    interchange_fee_amount: Optional[Decimal] = None
    processor_fields: Optional[str] = None

    # ── Timing / File ───────────────────────────────────────────────────────
    date_created: str
    time_created: Optional[str] = None
    date_processed: Optional[str] = None
    file_date: Optional[str] = None                    # FIX: was MISSING entirely
    file_name: Optional[str] = None
    inserted_by_user: Optional[str] = None

    @property
    def external_id(self) -> Optional[str]:
        """
        Stable customer identifier used as the upsert conflict key.

        Priority:
        1. card_first_six + card_last_four  (most stable — tied to the physical card)
        2. normalised name + country        (fallback if card digits missing)

        This replaces the broken first_name + last_name matching which
        creates duplicate customer records for the same person.
        """
        if self.card_first_six and self.card_last_four:
            return f"{self.card_first_six}_{self.card_last_four}"
        if self.sender_first_name and self.sender_last_name and self.sender_country:
            name = f"{self.sender_first_name}_{self.sender_last_name}".upper().strip()
            return f"{name}_{self.sender_country}"
        return None

    class Config:
        populate_by_name = True


# ── API Response Schemas ─────────────────────────────────────────────────────

class WebhookIngestResponse(BaseModel):
    session_id: str
    batch_id: str
    accepted: int
    rejected: int
    status: str


class IngestionSessionOut(BaseModel):
    id: str
    source_type: str
    file_name: Optional[str]
    total_records: int
    processed_records: int
    failed_records: int
    high_count: int
    medium_count: int
    low_count: int
    avg_risk_score: Optional[float]
    total_volume: Optional[float]
    status: str
    started_at: datetime
    completed_at: Optional[datetime]

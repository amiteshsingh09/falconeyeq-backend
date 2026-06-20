"""
All 13 AML rules for Falcon IQ.
Each rule returns a hit dict or None.
"""
from datetime import datetime, timezone

from app.config import settings
from app.rules.sanctions import check_sanctions_name


# ── R001 — STRUCTURING ────────────────────────────────────────────────────────
async def check_structuring(txn: dict, history: list[dict]) -> dict | None:
    amount = float(txn.get("settlement_amount", 0))
    if 9000 <= amount <= 9999:
        return {
            "rule_id": "R001",
            "rule_name": "STRUCTURING",
            "threshold_value": 9999,
            "actual_value": amount,
            "description": f"Amount AED {amount:.2f} within structuring range (9,000–9,999)",
            "severity": "HIGH",
        }
    return None


# ── R002 — HIGH_VELOCITY ──────────────────────────────────────────────────────
async def check_high_velocity(txn: dict, history: list[dict]) -> dict | None:
    txn_time_str = txn.get("date_created")
    if not txn_time_str:
        return None

    if isinstance(txn_time_str, datetime):
        txn_time = txn_time_str
    else:
        try:
            txn_time = datetime.fromisoformat(str(txn_time_str))
        except (ValueError, TypeError):
            return None

    one_hour_ago = txn_time.timestamp() - 3600

    recent = [
        h for h in history
        if _ts(h.get("date_created")) >= one_hour_ago
    ]
    if len(recent) >= 5:
        return {
            "rule_id": "R002",
            "rule_name": "HIGH_VELOCITY",
            "threshold_value": 5,
            "actual_value": len(recent),
            "description": f"{len(recent)} transactions from same account in 1 hour",
            "severity": "HIGH",
        }
    return None


# ── R003 — SANCTIONS_HIT ──────────────────────────────────────────────────────
async def check_sanctions(txn: dict, history: list[dict]) -> dict | None:
    sender = f"{txn.get('sender_first_name', '')} {txn.get('sender_last_name', '')}".strip()
    receiver = f"{txn.get('receiver_first_name', '')} {txn.get('receiver_last_name', '')}".strip()

    for name in [sender, receiver]:
        if not name:
            continue
        hits = check_sanctions_name(name)
        if hits:
            h = hits[0]
            return {
                "rule_id": "R003",
                "rule_name": "SANCTIONS_HIT",
                "threshold_value": 0,
                "actual_value": h["match_score"],
                "description": f"Name '{name}' matched on {h['list_name']} list (ref: {h['sanctions_ref']})",
                "severity": "CRITICAL",
            }
    return None


# ── R004 — ROUND_NUMBER_LARGE ─────────────────────────────────────────────────
async def check_round_number(txn: dict, history: list[dict]) -> dict | None:
    amount = float(txn.get("settlement_amount", 0))
    if amount > 50_000 and amount % 10_000 == 0:
        return {
            "rule_id": "R004",
            "rule_name": "ROUND_NUMBER_LARGE",
            "threshold_value": 50_000,
            "actual_value": amount,
            "description": f"Large round-number transaction: AED {amount:,.0f}",
            "severity": "MEDIUM",
        }
    return None


# ── R005 — NEW_PAYEE_LARGE ────────────────────────────────────────────────────
async def check_new_payee(txn: dict, history: list[dict]) -> dict | None:
    amount = float(txn.get("settlement_amount", 0))
    if amount <= 25_000:
        return None

    receiver = txn.get("receiver_customer_id") or (
        f"{txn.get('receiver_first_name', '')} {txn.get('receiver_last_name', '')}".strip()
    )
    if not receiver:
        return None

    previous_to_receiver = [
        h for h in history
        if (h.get("receiver_customer_id") == txn.get("receiver_customer_id"))
        or (
            h.get("receiver_first_name") == txn.get("receiver_first_name")
            and h.get("receiver_last_name") == txn.get("receiver_last_name")
        )
    ]
    if not previous_to_receiver:
        return {
            "rule_id": "R005",
            "rule_name": "NEW_PAYEE_LARGE",
            "threshold_value": 25_000,
            "actual_value": amount,
            "description": f"First transfer to new payee for AED {amount:,.2f}",
            "severity": "MEDIUM",
        }
    return None


# ── R006 — HIGH_RISK_COUNTRY ──────────────────────────────────────────────────
async def check_high_risk_country(txn: dict, history: list[dict]) -> dict | None:
    receiver_country = txn.get("receiver_country") or txn.get("receiver_address_country", "")
    if receiver_country and receiver_country.upper() in settings.fatf_country_set:
        return {
            "rule_id": "R006",
            "rule_name": "HIGH_RISK_COUNTRY",
            "threshold_value": 0,
            "actual_value": 1,
            "description": f"Receiver country {receiver_country} is on FATF high-risk list",
            "severity": "HIGH",
        }
    return None


# ── R007 — ODD_HOURS_LARGE ────────────────────────────────────────────────────
async def check_odd_hours(txn: dict, history: list[dict]) -> dict | None:
    amount = float(txn.get("settlement_amount", 0))
    if amount <= 10_000:
        return None

    time_str = txn.get("time_created", "")
    if not time_str:
        return None

    try:
        hour = int(str(time_str).split(":")[0])
    except (ValueError, IndexError):
        return None

    if hour >= 23 or hour < 5:
        return {
            "rule_id": "R007",
            "rule_name": "ODD_HOURS_LARGE",
            "threshold_value": 10_000,
            "actual_value": amount,
            "description": f"AED {amount:,.2f} transacted at odd hour ({hour:02d}:xx)",
            "severity": "MEDIUM",
        }
    return None


# ── R008 — RAPID_SUCCESSION ───────────────────────────────────────────────────
async def check_rapid_succession(txn: dict, history: list[dict]) -> dict | None:
    amount = float(txn.get("settlement_amount", 0))
    txn_time_str = txn.get("date_created")
    if not txn_time_str:
        return None

    if isinstance(txn_time_str, datetime):
        cutoff = txn_time_str.timestamp() - 86400
    else:
        try:
            cutoff = datetime.fromisoformat(str(txn_time_str)).timestamp() - 86400
        except (ValueError, TypeError):
            return None

    same_amount_24h = [
        h for h in history
        if abs(float(h.get("settlement_amount", 0)) - amount) < 0.01
        and _ts(h.get("date_created")) >= cutoff
    ]
    if len(same_amount_24h) >= 3:
        return {
            "rule_id": "R008",
            "rule_name": "RAPID_SUCCESSION",
            "threshold_value": 3,
            "actual_value": len(same_amount_24h),
            "description": f"Same amount AED {amount} sent {len(same_amount_24h)} times in 24h",
            "severity": "HIGH",
        }
    return None


# ── R009 — PEP_INVOLVEMENT ────────────────────────────────────────────────────
async def check_pep(txn: dict, history: list[dict]) -> dict | None:
    if txn.get("sender_is_pep") or txn.get("receiver_is_pep"):
        return {
            "rule_id": "R009",
            "rule_name": "PEP_INVOLVEMENT",
            "threshold_value": 0,
            "actual_value": 1,
            "description": "Transaction involves a Politically Exposed Person",
            "severity": "HIGH",
        }
    return None


# ── R010 — DORMANT_SPIKE ──────────────────────────────────────────────────────
async def check_dormant_spike(txn: dict, history: list[dict]) -> dict | None:
    amount = float(txn.get("settlement_amount", 0))
    if amount <= 20_000:
        return None

    txn_time_str = txn.get("date_created")
    if not txn_time_str:
        return None

    if isinstance(txn_time_str, datetime):
        txn_ts = txn_time_str.timestamp()
    else:
        try:
            txn_ts = datetime.fromisoformat(str(txn_time_str)).timestamp()
        except (ValueError, TypeError):
            return None

    ninety_days = 90 * 86400
    recent = [h for h in history if _ts(h.get("date_created")) >= txn_ts - ninety_days]
    if not recent:
        return {
            "rule_id": "R010",
            "rule_name": "DORMANT_SPIKE",
            "threshold_value": 20_000,
            "actual_value": amount,
            "description": f"Account dormant 90+ days, then AED {amount:,.2f} transaction",
            "severity": "MEDIUM",
        }
    return None


# ── R011 — BACK_TO_BACK ───────────────────────────────────────────────────────
async def check_back_to_back(txn: dict, history: list[dict]) -> dict | None:
    """Flag if a large inbound is followed by 80%+ outbound within 24h."""
    amount = float(txn.get("settlement_amount", 0))

    txn_time_str = txn.get("date_created")
    if not txn_time_str:
        return None

    if isinstance(txn_time_str, datetime):
        cutoff = txn_time_str.timestamp() - 86400
    else:
        try:
            cutoff = datetime.fromisoformat(str(txn_time_str)).timestamp() - 86400
        except (ValueError, TypeError):
            return None

    inbound_24h = sum(
        float(h.get("settlement_amount", 0))
        for h in history
        if h.get("receiver_customer_id") == txn.get("sender_customer_id")
        and _ts(h.get("date_created")) >= cutoff
    )
    if inbound_24h > 0 and amount >= inbound_24h * 0.8:
        return {
            "rule_id": "R011",
            "rule_name": "BACK_TO_BACK",
            "threshold_value": inbound_24h,
            "actual_value": amount,
            "description": f"Outbound AED {amount:,.2f} is ≥80% of inbound AED {inbound_24h:,.2f} within 24h",
            "severity": "HIGH",
        }
    return None


# ── R012 — SPLIT_TRANSACTION ──────────────────────────────────────────────────
async def check_split_transaction(txn: dict, history: list[dict]) -> dict | None:
    amount = float(txn.get("settlement_amount", 0))
    if amount >= 10_000:
        return None

    txn_time_str = txn.get("date_created")
    if not txn_time_str:
        return None

    if isinstance(txn_time_str, datetime):
        day_start = txn_time_str.replace(hour=0, minute=0, second=0).timestamp()
    else:
        try:
            dt = datetime.fromisoformat(str(txn_time_str))
            day_start = dt.replace(hour=0, minute=0, second=0).timestamp()
        except (ValueError, TypeError):
            return None

    same_receiver_today = [
        h for h in history
        if (h.get("receiver_customer_id") == txn.get("receiver_customer_id")
            or (h.get("receiver_first_name") == txn.get("receiver_first_name")
                and h.get("receiver_last_name") == txn.get("receiver_last_name")))
        and _ts(h.get("date_created")) >= day_start
        and float(h.get("settlement_amount", 0)) < 10_000
    ]
    if len(same_receiver_today) >= 3:
        return {
            "rule_id": "R012",
            "rule_name": "SPLIT_TRANSACTION",
            "threshold_value": 3,
            "actual_value": len(same_receiver_today),
            "description": f"{len(same_receiver_today)} sub-10k transactions to same receiver today",
            "severity": "HIGH",
        }
    return None


# ── R013 — CASH_HEAVY ─────────────────────────────────────────────────────────
async def check_cash_heavy(txn: dict, history: list[dict]) -> dict | None:
    amount = float(txn.get("settlement_amount", 0))
    funding = (txn.get("funding_source") or "").upper()

    if funding != "CASH" or amount <= 5_000:
        return None

    txn_time_str = txn.get("date_created")
    if not txn_time_str:
        return None

    if isinstance(txn_time_str, datetime):
        day_start = txn_time_str.replace(hour=0, minute=0, second=0).timestamp()
    else:
        try:
            dt = datetime.fromisoformat(str(txn_time_str))
            day_start = dt.replace(hour=0, minute=0, second=0).timestamp()
        except (ValueError, TypeError):
            return None

    cash_today = [
        h for h in history
        if (h.get("funding_source") or "").upper() == "CASH"
        and float(h.get("settlement_amount", 0)) > 5_000
        and _ts(h.get("date_created")) >= day_start
    ]
    if len(cash_today) >= 3:
        return {
            "rule_id": "R013",
            "rule_name": "CASH_HEAVY",
            "threshold_value": 3,
            "actual_value": len(cash_today),
            "description": f"{len(cash_today)} cash transactions >AED 5,000 today",
            "severity": "MEDIUM",
        }
    return None


# ── Helpers ───────────────────────────────────────────────────────────────────
def _ts(dt_val) -> float:
    if dt_val is None:
        return 0.0
    if isinstance(dt_val, (int, float)):
        return float(dt_val)
    if isinstance(dt_val, datetime):
        return dt_val.timestamp()
    try:
        return datetime.fromisoformat(str(dt_val)).timestamp()
    except (ValueError, TypeError):
        return 0.0

"""
Compute the 15 ML features for XGBoost + Isolation Forest scoring.
"""
from datetime import datetime

from app.config import settings


def compute_features(
    txn: dict,
    history: list[dict],
    rule_hits: list[dict],
) -> list[float]:
    amount = float(txn.get("settlement_amount", 0))
    time_str = txn.get("time_created", "00:00:00")

    # F1 — settlement_amount (log-scaled)
    import math
    f1_log_amount = math.log1p(amount)

    # F2 — hour of day (0-23)
    try:
        f2_hour = float(str(time_str).split(":")[0])
    except (ValueError, IndexError):
        f2_hour = 12.0

    # F3 — is cross-border (1/0)
    sender_country = txn.get("sender_country") or txn.get("sender_address_country", "")
    receiver_country = txn.get("receiver_country") or txn.get("receiver_address_country", "")
    f3_cross_border = 1.0 if sender_country != receiver_country else 0.0

    # F4 — receiver country is FATF high-risk
    f4_fatf_receiver = 1.0 if receiver_country.upper() in settings.fatf_country_set else 0.0

    # F5 — rule hit count
    f5_rule_hits = float(len(rule_hits))

    # F6 — rule has CRITICAL/HIGH severity
    f6_critical = float(
        any(h.get("severity") in ("CRITICAL", "HIGH") for h in rule_hits)
    )

    # F7 — z-score (capped at ±5)
    from app.ml.zscore import calculate_zscore
    f7_zscore = max(-5.0, min(5.0, calculate_zscore(amount, history)))

    # F8 — transaction count in last 24h
    txn_time = _get_ts(txn.get("date_created"))
    cutoff_24h = txn_time - 86400
    f8_txn_24h = float(sum(1 for h in history if _get_ts(h.get("date_created")) >= cutoff_24h))

    # F9 — transaction count in last 1h
    cutoff_1h = txn_time - 3600
    f9_txn_1h = float(sum(1 for h in history if _get_ts(h.get("date_created")) >= cutoff_1h))

    # F10 — total volume in last 7 days
    cutoff_7d = txn_time - 7 * 86400
    f10_vol_7d = sum(
        float(h.get("settlement_amount", 0))
        for h in history
        if _get_ts(h.get("date_created")) >= cutoff_7d
    )

    # F11 — avg transaction amount (last 30 txns)
    recent_amounts = [float(h.get("settlement_amount", 0)) for h in history[:30]]
    f11_avg_amount = (sum(recent_amounts) / len(recent_amounts)) if recent_amounts else 0.0

    # F12 — is sender on sanctions list
    from app.rules.sanctions import check_sanctions_name
    sender_name = f"{txn.get('sender_first_name', '')} {txn.get('sender_last_name', '')}".strip()
    f12_sanctions = 1.0 if (sender_name and check_sanctions_name(sender_name)) else 0.0

    # F13 — is funding source CASH
    f13_cash = 1.0 if (txn.get("funding_source") or "").upper() == "CASH" else 0.0

    # F14 — is PEP involved
    f14_pep = 1.0 if (txn.get("sender_is_pep") or txn.get("receiver_is_pep")) else 0.0

    # F15 — ratio to customer average (amount / avg_hist_amount)
    f15_ratio = (amount / f11_avg_amount) if f11_avg_amount > 0 else 1.0
    f15_ratio = min(f15_ratio, 50.0)  # cap outliers

    return [
        f1_log_amount, f2_hour, f3_cross_border, f4_fatf_receiver,
        f5_rule_hits, f6_critical, f7_zscore, f8_txn_24h, f9_txn_1h,
        f10_vol_7d, f11_avg_amount, f12_sanctions, f13_cash, f14_pep,
        f15_ratio,
    ]


def _get_ts(val) -> float:
    if val is None:
        return 0.0
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, datetime):
        return val.timestamp()
    try:
        return datetime.fromisoformat(str(val)).timestamp()
    except (ValueError, TypeError):
        return 0.0

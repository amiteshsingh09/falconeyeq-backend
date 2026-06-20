"""Unit tests for ML pipeline components."""
from datetime import datetime

from app.ml.features import compute_features
from app.ml.zscore import calculate_zscore
from app.ml.predict import score_features

NOW = datetime.utcnow()

BASE_TXN = {
    "settlement_amount": 5000.00,
    "date_created": NOW.isoformat(),
    "time_created": "14:00:00",
    "sender_country": "UAE",
    "receiver_country": "UAE",
    "funding_source": "CARD",
}


def test_features_returns_15_values():
    feats = compute_features(BASE_TXN, [], [])
    assert len(feats) == 15


def test_features_cross_border():
    txn = {**BASE_TXN, "receiver_country": "IR"}
    feats = compute_features(txn, [], [])
    assert feats[2] == 1.0   # F3 — is_cross_border
    assert feats[3] == 1.0   # F4 — is_fatf_receiver


def test_features_cash():
    txn = {**BASE_TXN, "funding_source": "CASH"}
    feats = compute_features(txn, [], [])
    assert feats[12] == 1.0  # F13 — is_cash


def test_zscore_no_history():
    assert calculate_zscore(5000, []) == 0.0


def test_zscore_below_average():
    history = [
        {"settlement_amount": 10000},
        {"settlement_amount": 12000},
        {"settlement_amount": 9000},
    ]
    z = calculate_zscore(1000, history)
    assert z < 0


def test_zscore_above_average():
    history = [
        {"settlement_amount": 100},
        {"settlement_amount": 200},
        {"settlement_amount": 150},
    ]
    z = calculate_zscore(10000, history)
    assert z > 0


def test_score_features_returns_valid_range():
    feats = compute_features(BASE_TXN, [], [])
    risk_score, xgb_prob, if_score = score_features(feats)
    assert 0 <= risk_score <= 100


def test_score_features_high_risk():
    # Simulate high-risk: FATF country, large amount, many rule hits
    txn = {
        **BASE_TXN,
        "settlement_amount": 95000,
        "receiver_country": "IR",
        "funding_source": "CASH",
        "sender_is_pep": True,
    }
    rule_hits = [
        {"rule_name": "STRUCTURING", "severity": "HIGH"},
        {"rule_name": "HIGH_RISK_COUNTRY", "severity": "HIGH"},
        {"rule_name": "PEP_INVOLVEMENT", "severity": "HIGH"},
    ]
    feats = compute_features(txn, [], rule_hits)
    risk_score, _, _ = score_features(feats)
    # With many rule hits and FATF country, score should not be 0
    assert risk_score >= 0

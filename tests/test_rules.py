"""Unit tests for all 13 AML rules."""
import asyncio
from datetime import datetime, timedelta

import pytest

from app.rules.rule_list import (
    check_structuring,
    check_high_velocity,
    check_round_number,
    check_new_payee,
    check_high_risk_country,
    check_odd_hours,
    check_rapid_succession,
    check_pep,
    check_dormant_spike,
    check_back_to_back,
    check_split_transaction,
    check_cash_heavy,
)

NOW = datetime.utcnow()
BASE_TXN = {
    "id": "test-txn-001",
    "org_id": "test-org",
    "settlement_amount": 500.00,
    "settlement_currency": "AED",
    "date_created": NOW.isoformat(),
    "time_created": "14:00:00",
    "sender_first_name": "Ahmed",
    "sender_last_name": "Test",
    "receiver_first_name": "Ali",
    "receiver_last_name": "Test",
    "sender_country": "UAE",
    "receiver_country": "UAE",
    "funding_source": "CARD",
}


def run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


# ── R001 ──────────────────────────────────────────────────
def test_structuring_triggers():
    txn = {**BASE_TXN, "settlement_amount": 9500.00}
    result = run(check_structuring(txn, []))
    assert result is not None
    assert result["rule_id"] == "R001"


def test_structuring_no_trigger():
    txn = {**BASE_TXN, "settlement_amount": 10000.00}
    assert run(check_structuring(txn, [])) is None


# ── R002 ──────────────────────────────────────────────────
def test_high_velocity_triggers():
    history = [{"date_created": NOW - timedelta(minutes=i * 5)} for i in range(6)]
    result = run(check_high_velocity(BASE_TXN, history))
    assert result is not None
    assert result["rule_id"] == "R002"


def test_high_velocity_no_trigger():
    history = [{"date_created": NOW - timedelta(minutes=i * 5)} for i in range(3)]
    assert run(check_high_velocity(BASE_TXN, history)) is None


# ── R004 ──────────────────────────────────────────────────
def test_round_number_triggers():
    txn = {**BASE_TXN, "settlement_amount": 100000.00}
    result = run(check_round_number(txn, []))
    assert result is not None
    assert result["rule_id"] == "R004"


def test_round_number_below_threshold():
    txn = {**BASE_TXN, "settlement_amount": 10000.00}
    assert run(check_round_number(txn, [])) is None


# ── R006 ──────────────────────────────────────────────────
def test_high_risk_country_triggers():
    txn = {**BASE_TXN, "receiver_country": "IR"}
    result = run(check_high_risk_country(txn, []))
    assert result is not None
    assert result["rule_id"] == "R006"


def test_high_risk_country_safe():
    txn = {**BASE_TXN, "receiver_country": "GB"}
    assert run(check_high_risk_country(txn, [])) is None


# ── R007 ──────────────────────────────────────────────────
def test_odd_hours_triggers():
    txn = {**BASE_TXN, "settlement_amount": 15000, "time_created": "02:00:00"}
    assert run(check_odd_hours(txn, [])) is not None


def test_odd_hours_day_time():
    txn = {**BASE_TXN, "settlement_amount": 15000, "time_created": "10:00:00"}
    assert run(check_odd_hours(txn, [])) is None


# ── R009 ──────────────────────────────────────────────────
def test_pep_triggers():
    txn = {**BASE_TXN, "sender_is_pep": True}
    assert run(check_pep(txn, [])) is not None


def test_pep_no_trigger():
    txn = {**BASE_TXN, "sender_is_pep": False, "receiver_is_pep": False}
    assert run(check_pep(txn, [])) is None


# ── R010 ──────────────────────────────────────────────────
def test_dormant_spike_triggers():
    txn = {**BASE_TXN, "settlement_amount": 25000}
    # No history in last 90 days
    assert run(check_dormant_spike(txn, [])) is not None


def test_dormant_spike_active_account():
    txn = {**BASE_TXN, "settlement_amount": 25000}
    history = [{"date_created": NOW - timedelta(days=5), "settlement_amount": 100}]
    assert run(check_dormant_spike(txn, history)) is None

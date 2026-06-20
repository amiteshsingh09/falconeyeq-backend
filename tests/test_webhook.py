"""Tests for webhook ingestion endpoint."""
import hashlib
import hmac
import json

import pytest
from httpx import AsyncClient


SAMPLE_TXN = {
    "transaction_reference_number": "TXN-TEST-001",
    "SETTLEMENT_AMOUNT": 9450.00,
    "SETTLEMENT_CURRENCY": "AED",
    "SENDER_FIRST_NAME": "Ahmed",
    "SENDER_LAST_NAME": "Al-Rashidi",
    "SENDER_ADDRESS_COUNTRY": "UAE",
    "RECEIVER_FIRST_NAME": "Ali",
    "RECEIVER_LAST_NAME": "Saeed",
    "RECEIVER_ADDRESS_COUNTRY": "UAE",
    "CARD_NUMBER": "4532XXXXXXXX1234",
    "DATE_CREATED": "2026-05-01T10:00:00",
    "TIME_CREATED": "10:00:00",
}


def make_signature(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


@pytest.mark.asyncio
async def test_webhook_missing_signature(client: AsyncClient):
    body = json.dumps([SAMPLE_TXN]).encode()
    resp = await client.post(
        "/api/v1/webhook/ingest",
        content=body,
        headers={"Content-Type": "application/json", "X-Org-Slug": "test-bank"},
    )
    assert resp.status_code in (401, 404)


@pytest.mark.asyncio
async def test_webhook_wrong_org(client: AsyncClient):
    body = json.dumps([SAMPLE_TXN]).encode()
    sig = make_signature(body, "test-secret")
    resp = await client.post(
        "/api/v1/webhook/ingest",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Org-Slug": "nonexistent-org",
            "X-Webhook-Signature": sig,
        },
    )
    assert resp.status_code == 404

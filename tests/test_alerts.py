"""Tests for alert API endpoints."""
import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_alert_queue_requires_auth(client: AsyncClient):
    resp = await client.get("/api/v1/alerts/queue")
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_alert_detail_requires_auth(client: AsyncClient):
    resp = await client.get("/api/v1/alerts/some-alert-id")
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_health_check(client: AsyncClient):
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"

"""Tests for the stage 0 HTTP API (bot disabled, no token)."""

import httpx

from app.config import Settings
from app.main import create_app


def make_client() -> httpx.AsyncClient:
    """Client against an app without a bot token and without .env influence."""
    app = create_app(Settings(_env_file=None, bot_token=""))
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_health() -> None:
    async with make_client() as client:
        response = await client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["bot_configured"] is False


async def test_auth_rejects_garbage() -> None:
    async with make_client() as client:
        response = await client.post("/api/auth", json={"init_data": "garbage"})
    assert response.status_code == 401


async def test_webhook_disabled_without_token() -> None:
    async with make_client() as client:
        response = await client.post("/bot", json={})
    assert response.status_code == 503

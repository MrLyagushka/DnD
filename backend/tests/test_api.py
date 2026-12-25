"""Tests for the stage 0 HTTP API (bot disabled, no token)."""

from pathlib import Path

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


async def test_index_served_no_cache(tmp_path: Path) -> None:
    """Telegram WebView не должен кэшировать входную страницу (старый UI после деплоя)."""
    (tmp_path / "index.html").write_text("<html><body>ok</body></html>")
    app = create_app(Settings(_env_file=None, bot_token="", static_dir=str(tmp_path)))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        root = await client.get("/")
        index = await client.get("/index.html")
    assert root.status_code == 200
    assert root.headers["cache-control"] == "no-cache"
    assert index.headers["cache-control"] == "no-cache"

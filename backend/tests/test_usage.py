"""Tests for admin-only usage statistics: monthly counters per user and donations."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

import app.api.voice as voice_api
from app.db.models import Donation
from app.voice.yandex import audio_hash, cache_path
from tests.test_chat import AUTH, FakeLLM, chat_client, create_character, text_chunk

KEY = "test-yandex-key"


@pytest.fixture
def fake_tts(monkeypatch: pytest.MonkeyPatch):
    async def fake_synthesize(text: str, voice: str, speed: float, api_key: str, data_dir: str) -> Path:
        path = cache_path(data_dir, audio_hash(text, voice, speed))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fake-mp3")
        return path

    monkeypatch.setattr(voice_api, "synthesize", fake_synthesize)


async def test_usage_forbidden_without_admin(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([])) as (client, _app):
        assert (await client.get("/api/usage", headers=AUTH)).status_code == 403


async def test_usage_forbidden_for_other_user(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([]), admin_id=999) as (client, _app):
        assert (await client.get("/api/usage", headers=AUTH)).status_code == 403


async def test_usage_counters_and_cache_hit(tmp_path: Path, fake_tts: None) -> None:
    llm = FakeLLM([[text_chunk("Ты входишь в таверну.")]], transcriptions=["иду в таверну"])
    async with chat_client(tmp_path, llm, admin_id=42, yandex_tts_api_key=KEY) as (client, _app):
        await create_character(client)
        assert (await client.post("/api/game/turn", json={"text": "осмотреться"}, headers=AUTH)).status_code == 200
        assert (await client.post("/api/voice/tts", json={"text": "Привет"}, headers=AUTH)).status_code == 200
        # повторная озвучка того же текста — из кэша, символы не считаются второй раз
        assert (await client.post("/api/voice/tts", json={"text": "Привет"}, headers=AUTH)).status_code == 200
        assert (
            await client.post("/api/voice/stt", files={"file": ("voice.webm", b"audio", "audio/webm")}, headers=AUTH)
        ).status_code == 200

        stats = (await client.get("/api/usage", headers=AUTH)).json()
        assert stats["month"] == datetime.now(UTC).strftime("%Y-%m")
        assert stats["turns"] == 1
        assert stats["tts_chars"] == len("Привет")
        assert stats["stt"] == 1
        assert stats["char_cap"] == 300_000
        assert stats["donations_count"] == 0
        assert stats["donations_xtr"] == 0
        assert stats["users"] == [{"tg_id": 42, "username": "tester", "turns": 1, "tts_chars": len("Привет"), "stt": 1}]


async def test_usage_donations_total(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([]), admin_id=42) as (client, app):
        async with app.state.sessionmaker() as session:
            session.add(Donation(tg_id=42, amount=200, charge_id="ch-1"))
            session.add(Donation(tg_id=7, amount=50, charge_id="ch-2"))
            await session.commit()
        stats = (await client.get("/api/usage", headers=AUTH)).json()
        assert stats["donations_count"] == 2
        assert stats["donations_xtr"] == 250
        assert stats["users"] == []

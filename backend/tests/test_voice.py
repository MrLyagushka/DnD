"""Tests for the voice API: STT via provider, Yandex SpeechKit TTS cache and monthly cap."""

from pathlib import Path

import pytest
from sqlalchemy import select

import app.api.voice as voice_api
from app.db.models import AudioCache
from app.voice import yandex
from app.voice.yandex import audio_hash, cache_path
from tests.test_chat import AUTH, FakeLLM, chat_client

KEY = "test-yandex-key"


@pytest.fixture
def fake_synthesis(monkeypatch: pytest.MonkeyPatch):
    calls: list[tuple[str, str, float]] = []

    async def fake_synthesize(text: str, voice: str, speed: float, api_key: str, data_dir: str) -> Path:
        calls.append((text, voice, speed))
        path = cache_path(data_dir, audio_hash(text, voice, speed))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fake-mp3")
        return path

    monkeypatch.setattr(voice_api, "synthesize", fake_synthesize)
    return calls


async def test_stt_returns_text(tmp_path: Path) -> None:
    llm = FakeLLM([], transcriptions=["иду в таверну"])
    async with chat_client(tmp_path, llm) as (client, _app):
        response = await client.post(
            "/api/voice/stt", files={"file": ("voice.webm", b"audio-bytes", "audio/webm")}, headers=AUTH
        )
        assert response.status_code == 200
        assert response.json() == {"text": "иду в таверну"}
        call = llm.calls[-1]
        assert call["model"] == "openai/gpt-4o-mini-transcribe"
        assert call["language"] == "ru"
        assert call["temperature"] == 0
        assert "DnD" in call["prompt"]


async def test_stt_503_without_llm(tmp_path: Path) -> None:
    async with chat_client(tmp_path) as (client, _app):
        response = await client.post(
            "/api/voice/stt", files={"file": ("voice.webm", b"audio-bytes", "audio/webm")}, headers=AUTH
        )
        assert response.status_code == 503


async def test_stt_rejects_empty_audio(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([])) as (client, _app):
        response = await client.post("/api/voice/stt", files={"file": ("voice.webm", b"", "audio/webm")}, headers=AUTH)
        assert response.status_code == 422


async def test_tts_synthesizes_and_caches(tmp_path: Path, fake_synthesis: list[tuple[str, str, float]]) -> None:
    async with chat_client(tmp_path, FakeLLM([]), yandex_tts_api_key=KEY) as (client, app):
        first = await client.post("/api/voice/tts", json={"text": "Привет, путник"}, headers=AUTH)
        assert first.status_code == 200
        assert first.headers["content-type"] == "audio/mpeg"
        assert first.content == b"fake-mp3"

        second = await client.post("/api/voice/tts", json={"text": "Привет, путник"}, headers=AUTH)
        assert second.status_code == 200
        assert fake_synthesis == [("Привет, путник", "alena", 1.0)]

        async with app.state.sessionmaker() as session:
            rows = (await session.execute(select(AudioCache))).scalars().all()
        assert len(rows) == 1
        assert rows[0].chars == len("Привет, путник")
        assert rows[0].voice == "alena"


async def test_tts_503_without_key(tmp_path: Path, fake_synthesis: list[tuple[str, str, float]]) -> None:
    async with chat_client(tmp_path, FakeLLM([])) as (client, _app):
        response = await client.post("/api/voice/tts", json={"text": "Привет"}, headers=AUTH)
        assert response.status_code == 503
        assert fake_synthesis == []


async def test_tts_monthly_cap(tmp_path: Path, fake_synthesis: list[tuple[str, str, float]]) -> None:
    async with chat_client(tmp_path, FakeLLM([]), tts_monthly_char_cap=5, yandex_tts_api_key=KEY) as (client, app):
        response = await client.post("/api/voice/tts", json={"text": "Привет"}, headers=AUTH)
        assert response.status_code == 429
        assert fake_synthesis == []

        async with app.state.sessionmaker() as session:
            session.add(AudioCache(hash="x" * 64, voice="alena", chars=5))
            await session.commit()
        status = (await client.get("/api/voice/status", headers=AUTH)).json()
        assert status["tts_enabled"] is False
        assert status["chars_used"] == 5


async def test_voice_status_defaults(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([]), yandex_tts_api_key=KEY) as (client, _app):
        status = (await client.get("/api/voice/status", headers=AUTH)).json()
        assert status == {
            "tts_enabled": True,
            "chars_used": 0,
            "char_cap": 300_000,
            "voice": "alena",
            "speed": 1.0,
            "stt_configured": True,
        }
    async with chat_client(tmp_path, FakeLLM([])) as (client, _app):
        status = (await client.get("/api/voice/status", headers=AUTH)).json()
        assert status["tts_enabled"] is False


async def test_tts_uses_user_voice_speed_is_client_side(
    tmp_path: Path, fake_synthesis: list[tuple[str, str, float]]
) -> None:
    async with chat_client(tmp_path, FakeLLM([]), yandex_tts_api_key=KEY) as (client, _app):
        await client.put("/api/settings", json={"tts_voice": "filipp", "tts_speed": 1.5}, headers=AUTH)
        response = await client.post("/api/voice/tts", json={"text": "Привет"}, headers=AUTH)
        assert response.status_code == 200
        # синтез всегда на 1.0 (Yandex ломает речь при ускорении); темп задаёт плеер через playbackRate
        assert fake_synthesis == [("Привет", "filipp", 1.0)]
        status = (await client.get("/api/voice/status", headers=AUTH)).json()
        assert status["voice"] == "filipp" and status["speed"] == 1.5


async def test_synthesize_mp3_and_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, str, float]] = []

    async def fake_request(text: str, voice: str, speed: float, api_key: str) -> bytes:
        calls.append((text, voice, speed))
        return b"mp3-bytes"

    monkeypatch.setattr(yandex, "_request_audio", fake_request)
    first = await yandex.synthesize("Привет", "alena", 1.0, KEY, str(tmp_path))
    second = await yandex.synthesize("Привет", "alena", 1.0, KEY, str(tmp_path))
    assert first == second
    assert calls == [("Привет", "alena", 1.0)]
    assert first.read_bytes() == b"mp3-bytes"
    assert list((tmp_path / "audio").glob("*.tmp")) == []


async def test_synthesize_failure_leaves_no_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def broken_request(text: str, voice: str, speed: float, api_key: str) -> bytes:
        raise RuntimeError("yandex failed")

    monkeypatch.setattr(yandex, "_request_audio", broken_request)
    with pytest.raises(RuntimeError):
        await yandex.synthesize("текст", "alena", 1.0, KEY, str(tmp_path))
    assert not cache_path(str(tmp_path), audio_hash("текст", "alena", 1.0)).exists()
    assert list((tmp_path / "audio").glob("*.tmp")) == []


async def test_synthesize_rejects_unknown_voice(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="неизвестный голос Yandex"):
        await yandex.synthesize("текст", "aidar", 1.0, KEY, str(tmp_path))


async def test_synthesize_requires_key(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="YANDEX_TTS_API_KEY"):
        await yandex.synthesize("текст", "alena", 1.0, "", str(tmp_path))


async def test_synthesize_empty_audio_not_cached(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def empty_request(text: str, voice: str, speed: float, api_key: str) -> bytes:
        return b""

    monkeypatch.setattr(yandex, "_request_audio", empty_request)
    with pytest.raises(RuntimeError, match="пустое аудио"):
        await yandex.synthesize("Привет", "alena", 1.0, KEY, str(tmp_path))
    assert not cache_path(str(tmp_path), audio_hash("Привет", "alena", 1.0)).exists()
    assert list((tmp_path / "audio").glob("*.tmp")) == []

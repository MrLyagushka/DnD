"""Tests for stage 4 voice API: STT via provider, Edge TTS cache and monthly cap."""

from pathlib import Path

import pytest
from sqlalchemy import select

import app.api.voice as voice_api
from app.db.models import AudioCache
from app.voice import tts
from app.voice.tts import audio_hash, cache_path
from tests.test_chat import AUTH, FakeLLM, chat_client


@pytest.fixture
def fake_synthesis(monkeypatch: pytest.MonkeyPatch):
    calls: list[str] = []

    async def fake_synthesize(text: str, voice: str, data_dir: str) -> Path:
        calls.append(text)
        path = cache_path(data_dir, audio_hash(text, voice))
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


async def test_tts_synthesizes_and_caches(tmp_path: Path, fake_synthesis: list[str]) -> None:
    async with chat_client(tmp_path, FakeLLM([])) as (client, app):
        first = await client.post("/api/voice/tts", json={"text": "Привет, путник"}, headers=AUTH)
        assert first.status_code == 200
        assert first.headers["content-type"] == "audio/mpeg"
        assert first.content == b"fake-mp3"

        second = await client.post("/api/voice/tts", json={"text": "Привет, путник"}, headers=AUTH)
        assert second.status_code == 200
        assert fake_synthesis == ["Привет, путник"]

        async with app.state.sessionmaker() as session:
            rows = (await session.execute(select(AudioCache))).scalars().all()
        assert len(rows) == 1
        assert rows[0].chars == len("Привет, путник")
        assert rows[0].voice == "ru-RU-DmitryNeural"


async def test_tts_monthly_cap(tmp_path: Path, fake_synthesis: list[str]) -> None:
    async with chat_client(tmp_path, FakeLLM([]), tts_monthly_char_cap=5) as (client, app):
        response = await client.post("/api/voice/tts", json={"text": "Привет"}, headers=AUTH)
        assert response.status_code == 429
        assert fake_synthesis == []

        async with app.state.sessionmaker() as session:
            session.add(AudioCache(hash="x" * 64, voice="ru-RU-DmitryNeural", chars=5))
            await session.commit()
        status = (await client.get("/api/voice/status", headers=AUTH)).json()
        assert status["tts_enabled"] is False
        assert status["chars_used"] == 5


async def test_voice_status_defaults(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([])) as (client, _app):
        status = (await client.get("/api/voice/status", headers=AUTH)).json()
        assert status == {
            "tts_enabled": True,
            "chars_used": 0,
            "char_cap": 300_000,
            "voice": "ru-RU-DmitryNeural",
            "stt_configured": True,
        }


async def test_synthesize_retries_interrupted_stream(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    attempts: list[str] = []

    class FlakyCommunicate:
        def __init__(self, text: str, voice: str) -> None:
            pass

        async def save(self, path: str) -> None:
            attempts.append(path)
            if len(attempts) == 1:
                Path(path).write_bytes(b"partial")
                raise RuntimeError("connection closed mid-audio")
            Path(path).write_bytes(b"full-mp3")

    monkeypatch.setattr(tts.edge_tts, "Communicate", FlakyCommunicate)
    result = await tts.synthesize("текст", "ru-RU-DmitryNeural", str(tmp_path))
    assert result.read_bytes() == b"full-mp3"
    assert len(attempts) == 2
    assert list((tmp_path / "audio").glob("*.tmp")) == []


async def test_synthesize_failure_leaves_no_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class BrokenCommunicate:
        def __init__(self, text: str, voice: str) -> None:
            pass

        async def save(self, path: str) -> None:
            Path(path).write_bytes(b"partial")
            raise RuntimeError("connection closed mid-audio")

    monkeypatch.setattr(tts.edge_tts, "Communicate", BrokenCommunicate)
    with pytest.raises(RuntimeError):
        await tts.synthesize("текст", "ru-RU-DmitryNeural", str(tmp_path))
    assert not cache_path(str(tmp_path), audio_hash("текст", "ru-RU-DmitryNeural")).exists()
    assert list((tmp_path / "audio").glob("*.tmp")) == []

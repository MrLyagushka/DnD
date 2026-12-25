"""Yandex SpeechKit TTS (API v1) with a filesystem cache keyed by sha256(voice+speed+text)."""

import asyncio
import hashlib
import uuid
from pathlib import Path

import httpx

VOICES = ("alena", "filipp", "ermil", "jane", "oksana", "zahar")
SYNTH_URL = "https://tts.api.cloud.yandex.net/speech/v1/tts:synthesize"
MAX_CHARS = 5000


def audio_hash(text: str, voice: str, speed: float) -> str:
    return hashlib.sha256(f"yandex:{voice}:{speed}:{text}".encode()).hexdigest()


def cache_path(data_dir: str, digest: str) -> Path:
    return Path(data_dir) / "audio" / f"{digest}.mp3"


async def _request_audio(text: str, voice: str, speed: float, api_key: str) -> bytes:
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(
            SYNTH_URL,
            headers={"Authorization": f"Api-Key {api_key}"},
            data={"text": text, "lang": "ru-RU", "voice": voice, "format": "mp3", "speed": str(speed)},
        )
    if response.status_code != 200:
        raise RuntimeError(f"Yandex TTS HTTP {response.status_code}: {response.text[:200]}")
    return response.content


async def synthesize(text: str, voice: str, speed: float, api_key: str, data_dir: str) -> Path:
    """Return the cached mp3 path, synthesizing it via Yandex SpeechKit on a miss."""
    path = cache_path(data_dir, audio_hash(text, voice, speed))
    if path.exists():
        return path
    if voice not in VOICES:
        raise ValueError(f"неизвестный голос Yandex: {voice} (доступны: {', '.join(VOICES)})")
    if not 0.5 <= speed <= 2.0:
        raise ValueError("скорость озвучки: от 0.5 до 2.0")
    if not api_key:
        raise ValueError("не задан YANDEX_TTS_API_KEY")
    if len(text) > MAX_CHARS:
        raise ValueError(f"текст длиннее {MAX_CHARS} символов")
    audio = await _request_audio(text, voice, speed, api_key)
    if not audio:
        raise RuntimeError("Yandex TTS вернул пустое аудио")
    path.parent.mkdir(parents=True, exist_ok=True)
    # Публикуем в кэш только целый файл: частичный mp3 иначе залипнет навсегда.
    tmp = path.with_name(f"{path.stem}.{uuid.uuid4().hex}.tmp")
    try:
        await asyncio.to_thread(tmp.write_bytes, audio)
        tmp.replace(path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    return path

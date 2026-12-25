"""Local Silero TTS (torch, CPU) with a filesystem cache keyed by sha256(voice+text)."""

import asyncio
import hashlib
import re
import uuid
import wave
from pathlib import Path

import numpy as np

MAX_CHUNK_CHARS = 600
SAMPLE_RATE = 24_000
SPEAKERS = ("aidar", "baya", "kseniya", "xenia", "eugene")

_model = None
_model_dir: str | None = None


def audio_hash(text: str, voice: str) -> str:
    return hashlib.sha256(f"{voice}:{text}".encode()).hexdigest()


def cache_path(data_dir: str, digest: str) -> Path:
    return Path(data_dir) / "audio" / f"{digest}.wav"


def _get_tts(model_dir: str):
    global _model, _model_dir
    if _model is None or _model_dir != model_dir:
        # torch импортируется лениво: без озвучки процесс не платит ~300 МБ RAM и время импорта.
        import torch
        from torch.package import PackageImporter

        torch.set_num_threads(1)
        path = Path(model_dir) / "v4_ru.pt"
        if not path.exists():
            raise FileNotFoundError(f"нет модели Silero: {path} (make tts-model)")
        _model = PackageImporter(str(path)).load_pickle("tts_models", "model")
        _model.to(torch.device("cpu"))
        _model_dir = model_dir
    return _model


def _chunks(text: str) -> list[str]:
    """Длинные тексты режем по предложениям — Silero принимает ограниченный кусок."""
    chunks: list[str] = []
    current = ""
    for sentence in re.split(r"(?<=[.!?…\n])\s+", text.strip()):
        if not sentence:
            continue
        if current and len(current) + len(sentence) + 1 > MAX_CHUNK_CHARS:
            chunks.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
        while len(current) > MAX_CHUNK_CHARS:
            chunks.append(current[:MAX_CHUNK_CHARS])
            current = current[MAX_CHUNK_CHARS:]
    if current:
        chunks.append(current)
    return chunks


def _render_audio(text: str, speaker: str, model_dir: str) -> tuple[np.ndarray, int]:
    model = _get_tts(model_dir)
    pause = np.zeros(int(SAMPLE_RATE * 0.15), dtype=np.float32)
    parts: list[np.ndarray] = []
    for chunk in _chunks(text):
        # Silero требует законченное предложение; кусок после жёсткой резки мог остаться без точки.
        if chunk[-1] not in ".!?…":
            chunk += "."
        audio = model.apply_tts(text=chunk, speaker=speaker, sample_rate=SAMPLE_RATE, put_accent=True, put_yo=True)
        samples = np.asarray(audio.numpy(), dtype=np.float32)
        # При сбое синтеза движок может вернуть 0 сэмплов без исключения — не кэшируем тишину.
        if samples.size == 0:
            raise RuntimeError(f"Silero вернул пустое аудио для: {chunk[:60]!r}")
        parts.append(samples)
        parts.append(pause)
    return (np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)), SAMPLE_RATE


def _write_wav(path: Path, audio: np.ndarray, sample_rate: int) -> None:
    pcm = np.clip(audio * 32767, -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm.tobytes())


async def synthesize(text: str, voice: str, data_dir: str, model_dir: str) -> Path:
    """Return the cached wav path, synthesizing it locally via Silero on a miss."""
    path = cache_path(data_dir, audio_hash(text, voice))
    if path.exists():
        return path
    if voice not in SPEAKERS:
        raise ValueError(f"неизвестный голос Silero: {voice} (доступны: {', '.join(SPEAKERS)})")
    path.parent.mkdir(parents=True, exist_ok=True)
    audio, sample_rate = await asyncio.to_thread(_render_audio, text, voice, model_dir)
    # Публикуем в кэш только целый файл: частичный wav иначе залипнет навсегда.
    tmp = path.with_name(f"{path.stem}.{uuid.uuid4().hex}.tmp")
    try:
        await asyncio.to_thread(_write_wav, tmp, audio, sample_rate)
        tmp.replace(path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    return path

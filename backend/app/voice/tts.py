"""Local Piper TTS (sherpa-onnx, CPU) with a filesystem cache keyed by sha256(voice+text)."""

import asyncio
import hashlib
import re
import uuid
import wave
from pathlib import Path

import numpy as np
import sherpa_onnx

MAX_CHUNK_CHARS = 600
SPEAKERS = ("dmitri",)

_tts: sherpa_onnx.OfflineTts | None = None
_tts_dir: str | None = None


def audio_hash(text: str, voice: str) -> str:
    return hashlib.sha256(f"{voice}:{text}".encode()).hexdigest()


def cache_path(data_dir: str, digest: str) -> Path:
    return Path(data_dir) / "audio" / f"{digest}.wav"


def _get_tts(model_dir: str) -> sherpa_onnx.OfflineTts:
    global _tts, _tts_dir
    if _tts is None or _tts_dir != model_dir:
        directory = Path(model_dir)
        # Имя onnx-файла у Piper-архивов разное (model.int8.onnx / ru_RU-dmitri-medium.onnx).
        models = sorted(directory.glob("*.onnx"))
        if not models:
            raise FileNotFoundError(f"нет Piper-модели (*.onnx) в {model_dir}")
        model = next((m for m in models if "int8" in m.name), models[0])
        _tts = sherpa_onnx.OfflineTts(
            sherpa_onnx.OfflineTtsConfig(
                model=sherpa_onnx.OfflineTtsModelConfig(
                    vits=sherpa_onnx.OfflineTtsVitsModelConfig(
                        model=str(model),
                        tokens=str(directory / "tokens.txt"),
                        data_dir=str(directory / "espeak-ng-data"),
                    ),
                    num_threads=1,
                ),
            )
        )
        _tts_dir = model_dir
    return _tts


def _chunks(text: str) -> list[str]:
    """Длинные тексты режем по предложениям — движок принимает ограниченный кусок."""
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
    tts = _get_tts(model_dir)
    pause = np.zeros(int(tts.sample_rate * 0.15), dtype=np.float32)
    parts: list[np.ndarray] = []
    for chunk in _chunks(text):
        audio = tts.generate(chunk, sid=0, speed=1.0)
        samples = np.asarray(audio.samples, dtype=np.float32)
        # sherpa-onnx при сбое фонемизации возвращает 0 сэмплов без исключения — не кэшируем тишину.
        if samples.size == 0:
            raise RuntimeError(f"Piper вернул пустое аудио для: {chunk[:60]!r}")
        parts.append(samples)
        parts.append(pause)
    return (np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)), tts.sample_rate


def _write_wav(path: Path, audio: np.ndarray, sample_rate: int) -> None:
    pcm = np.clip(audio * 32767, -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm.tobytes())


async def synthesize(text: str, voice: str, data_dir: str, model_dir: str) -> Path:
    """Return the cached wav path, synthesizing it locally via Piper on a miss."""
    path = cache_path(data_dir, audio_hash(text, voice))
    if path.exists():
        return path
    if voice not in SPEAKERS:
        raise ValueError(f"неизвестный голос Piper: {voice} (доступны: {', '.join(SPEAKERS)})")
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

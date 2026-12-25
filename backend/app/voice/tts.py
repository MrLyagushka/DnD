"""Edge TTS synthesis with a filesystem cache keyed by sha256(voice+text)."""

import hashlib
import uuid
from pathlib import Path

import edge_tts


def audio_hash(text: str, voice: str) -> str:
    return hashlib.sha256(f"{voice}:{text}".encode()).hexdigest()


def cache_path(data_dir: str, digest: str) -> Path:
    return Path(data_dir) / "audio" / f"{digest}.mp3"


async def _save_complete(text: str, voice: str, tmp: Path) -> None:
    try:
        await edge_tts.Communicate(text, voice).save(str(tmp))
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


async def synthesize(text: str, voice: str, data_dir: str) -> Path:
    """Return the cached mp3 path, synthesizing it via Edge TTS on a miss."""
    path = cache_path(data_dir, audio_hash(text, voice))
    if path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    # Поток Microsoft может оборваться на середине: пишем во временный файл
    # и публикуем в кэш только целиком, иначе обрезанный mp3 залипнет навсегда.
    tmp = path.with_name(f"{path.stem}.{uuid.uuid4().hex}.tmp")
    try:
        await _save_complete(text, voice, tmp)
    except Exception:
        await _save_complete(text, voice, tmp)
    tmp.replace(path)
    return path

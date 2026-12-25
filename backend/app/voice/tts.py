"""Edge TTS synthesis with a filesystem cache keyed by sha256(voice+text)."""

import hashlib
from pathlib import Path

import edge_tts


def audio_hash(text: str, voice: str) -> str:
    return hashlib.sha256(f"{voice}:{text}".encode()).hexdigest()


def cache_path(data_dir: str, digest: str) -> Path:
    return Path(data_dir) / "audio" / f"{digest}.mp3"


async def synthesize(text: str, voice: str, data_dir: str) -> Path:
    """Return the cached mp3 path, synthesizing it via Edge TTS on a miss."""
    path = cache_path(data_dir, audio_hash(text, voice))
    if path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    await edge_tts.Communicate(text, voice).save(str(path))
    return path

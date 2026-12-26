"""Голоса NPC: метки [[Имя|м]] в ответе рассказчика, закрепление голоса и нарезка на реплики."""

import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import NpcVoice

VOICES_BY_GENDER = {"м": ("filipp", "ermil", "zahar"), "ж": ("alena", "jane", "oksana")}

MARKER_RE = re.compile(r"\[\[\s*([^\[\]|\n]{1,40}?)\s*\|\s*([мжМЖ])\s*\]\][ \t]*")
# начало ещё не дописанной метки в конце буфера стрима
PARTIAL_MARKER_RE = re.compile(r"\[(\[[^\[\]\n]{0,50}\]?)?$")
_QUOTED_RE = re.compile(MARKER_RE.pattern + r"[^«\[]{0,160}«([^»]+)»")


def extract_speech(raw: str) -> list[dict]:
    """Кто какую реплику «…» произносит."""
    found = dict.fromkeys(_QUOTED_RE.findall(raw))  # повтор модели — одна реплика
    return [{"speaker": name, "gender": g.lower(), "line": line} for name, g, line in found]


def restore_markers(content: str, speech: list[dict]) -> str:
    """Вернуть метки в историю для модели, иначе она перестанет их ставить."""
    for part in speech:
        quoted = f"«{part['line']}»"
        content = content.replace(quoted, f"[[{part['speaker']}|{part['gender']}]]{quoted}", 1)
    return content


async def assign_voices(session: AsyncSession, campaign_id: int, speech: list[dict], narrator: str) -> list[dict]:
    """Дописать каждой реплике голос; за NPC он закрепляется на всю кампанию."""
    rows = (await session.execute(select(NpcVoice).where(NpcVoice.campaign_id == campaign_id))).scalars().all()
    known = {row.name: row.voice for row in rows}
    for part in speech:
        key = part["speaker"].casefold().replace("ё", "е")
        if key not in known:
            pool = [v for v in VOICES_BY_GENDER[part["gender"]] if v != narrator]
            used = list(known.values())
            known[key] = min(pool, key=used.count)
            session.add(NpcVoice(campaign_id=campaign_id, name=key, voice=known[key]))
        part["voice"] = known[key]
    return speech


def _avoid(voice: str, narrator: str) -> str:
    """У слушателя голос рассказчика может совпасть с голосом NPC — берём соседний."""
    if voice != narrator:
        return voice
    for pool in VOICES_BY_GENDER.values():
        if voice in pool:
            return pool[(pool.index(voice) + 1) % len(pool)]
    return voice


def split_segments(text: str, speech: list[dict], narrator: str) -> list[tuple[str, str]]:
    """Разрезать текст на (фрагмент, голос): реплики — голосом NPC, остальное — рассказчиком."""
    segments: list[tuple[str, str]] = []
    pos = 0

    def push(chunk: str, voice: str) -> None:
        chunk = chunk.strip()
        # куски без букв и цифр («.», «—») не озвучиваются
        if not any(ch.isalnum() for ch in chunk):
            return
        if segments and segments[-1][1] == voice:
            segments[-1] = (f"{segments[-1][0]} {chunk}", voice)
        else:
            segments.append((chunk, voice))

    for part in speech:
        start = text.find(f"«{part['line']}»", pos)
        if start < 0:
            continue
        push(text[pos:start], narrator)
        push(part["line"], _avoid(part["voice"], narrator))
        pos = start + len(part["line"]) + 2
    push(text[pos:], narrator)
    return segments

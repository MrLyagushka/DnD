"""Voice API: tap-to-talk STT and cached Yandex SpeechKit TTS with a monthly character cap."""

from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import SessionDep, UserDep, get_active_campaign, get_user_settings
from app.db.models import AudioCache, Message, UsageEvent
from app.llm.sanitize import strip_mechanics
from app.voice.speakers import split_segments
from app.voice.stt import transcribe
from app.voice.yandex import audio_hash, cache_path, synthesize

router = APIRouter(prefix="/api/voice", tags=["voice"])

MAX_AUDIO_BYTES = 10 * 1024 * 1024
MAX_TTS_CHARS = 5000


class TtsRequest(BaseModel):
    """Body of POST /api/voice/tts."""

    text: str = Field(min_length=1, max_length=MAX_TTS_CHARS)
    message_id: int | None = None  # сообщение рассказчика: реплики NPC озвучиваются их голосами


def _month_start() -> datetime:
    return datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0, tzinfo=None)


async def _chars_used(session: AsyncSession) -> int:
    return (
        await session.execute(
            select(func.coalesce(func.sum(AudioCache.chars), 0)).where(AudioCache.created_at >= _month_start())
        )
    ).scalar_one()


async def _voice_prefs(request: Request, user, session: AsyncSession) -> tuple[str, float]:
    settings = request.app.state.settings
    row = await get_user_settings(user, session)
    return (row.tts_voice or settings.tts_model, row.tts_speed if row.tts_speed is not None else settings.tts_speed)


@router.get("/status")
async def status(request: Request, user: UserDep, session: SessionDep) -> dict:
    settings = request.app.state.settings
    used = await _chars_used(session)
    voice, speed = await _voice_prefs(request, user, session)
    return {
        "tts_enabled": bool(settings.yandex_tts_api_key) and used < settings.tts_monthly_char_cap,
        "chars_used": used,
        "char_cap": settings.tts_monthly_char_cap,
        "voice": voice,
        "speed": speed,
        "stt_configured": request.app.state.llm is not None,
    }


@router.post("/stt")
async def stt(request: Request, file: UploadFile, user: UserDep, session: SessionDep) -> dict:
    llm = request.app.state.llm
    settings = request.app.state.settings
    if llm is None:
        raise HTTPException(status_code=503, detail="STT не настроен: заполни LLM_API_KEY")
    audio = await file.read()
    if not audio:
        raise HTTPException(status_code=422, detail="пустое аудио")
    if len(audio) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="аудио больше 10 МБ")
    try:
        # Последняя запись сохраняется для диагностики качества распознавания
        suffix = ".mp4" if "mp4" in (file.content_type or "") else ".webm"
        (Path(settings.data_dir) / f"last-stt{suffix}").write_bytes(audio)
    except OSError:
        pass
    try:
        text = await transcribe(
            llm, settings.asr_model, audio, file.filename or "voice.webm", file.content_type or "audio/webm"
        )
    except Exception as exc:
        raise HTTPException(
            status_code=502, detail=f"распознавание не удалось (модель {settings.asr_model}): {exc}"
        ) from exc
    session.add(UsageEvent(user_id=user.id, kind="stt", amount=1))
    await session.commit()
    return {"text": text}


@router.post("/tts", response_model=None)
async def tts(body: TtsRequest, request: Request, user: UserDep, session: SessionDep) -> Response:
    settings = request.app.state.settings
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=422, detail="пустой текст")
    if not settings.yandex_tts_api_key:
        raise HTTPException(status_code=503, detail="озвучка не настроена: заполни YANDEX_TTS_API_KEY")
    user_id = user.id
    voice, _speed = await _voice_prefs(request, user, session)
    segments = [(text, voice)]
    if body.message_id is not None:
        campaign = await get_active_campaign(user, session)
        message = await session.get(Message, body.message_id)
        if message is None or campaign is None or message.campaign_id != campaign.id:
            raise HTTPException(status_code=404, detail="сообщение не найдено")
        if message.role == "assistant" and message.speech:
            segments = split_segments(strip_mechanics(message.content), message.speech, voice) or segments
    # Yandex v1 ломает речь при speed > 1: синтезируем на 1.0, темп задаёт плеер (playbackRate).
    # Кэш по (текст, голос), общий для всех скоростей и игроков.
    paths = []
    for chunk, chunk_voice in segments:
        digest = audio_hash(chunk, chunk_voice, 1.0)
        path = cache_path(settings.data_dir, digest)
        if not path.exists():
            used = await _chars_used(session)
            if used + len(chunk) > settings.tts_monthly_char_cap:
                raise HTTPException(status_code=429, detail="месячный лимит озвучки исчерпан — текст без звука")
            try:
                await synthesize(chunk, chunk_voice, 1.0, settings.yandex_tts_api_key, settings.data_dir)
            except Exception as exc:
                raise HTTPException(status_code=502, detail=f"озвучка не удалась (голос {chunk_voice}): {exc}") from exc
            session.add(AudioCache(hash=digest, voice=chunk_voice, chars=len(chunk)))
            session.add(UsageEvent(user_id=user_id, kind="tts_chars", amount=len(chunk)))
            try:
                await session.commit()
            except IntegrityError:  # тот же фрагмент одновременно озвучил другой игрок партии
                await session.rollback()
        paths.append(path)
    if len(paths) == 1:
        return FileResponse(paths[0], media_type="audio/mpeg", filename=paths[0].name)
    # MP3 — поток независимых кадров, поэтому куски склеиваются простым сложением байтов
    return Response(b"".join(p.read_bytes() for p in paths), media_type="audio/mpeg")

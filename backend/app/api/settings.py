"""User settings API: TTS voice and speed (per-user, stored server-side)."""

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.deps import SessionDep, UserDep, get_user_settings
from app.voice.yandex import VOICES

router = APIRouter(prefix="/api/settings", tags=["settings"])


class SettingsBody(BaseModel):
    """Body of PUT /api/settings."""

    tts_voice: str
    tts_speed: float = Field(ge=0.5, le=2.0)


def _effective(row, settings) -> dict:
    return {
        "tts_voice": row.tts_voice or settings.tts_model,
        "tts_speed": row.tts_speed if row.tts_speed is not None else settings.tts_speed,
        "voices": list(VOICES),
    }


@router.get("")
async def get_settings(request: Request, user: UserDep, session: SessionDep) -> dict:
    row = await get_user_settings(user, session)
    return _effective(row, request.app.state.settings)


@router.put("")
async def put_settings(body: SettingsBody, request: Request, user: UserDep, session: SessionDep) -> dict:
    if body.tts_voice not in VOICES:
        raise HTTPException(status_code=422, detail=f"неизвестный голос: {body.tts_voice}")
    row = await get_user_settings(user, session)
    row.tts_voice = body.tts_voice
    row.tts_speed = body.tts_speed
    await session.commit()
    return _effective(row, request.app.state.settings)

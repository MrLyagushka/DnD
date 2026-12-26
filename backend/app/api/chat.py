"""Chat API: SSE game turns and history (narrator model comes from .env)."""

import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import SessionDep, UserDep, get_active_campaign, get_active_character, get_user_settings
from app.db.models import Campaign, Character, Message, UsageEvent
from app.llm.narrator import run_turn
from app.llm.prompts import INTRO_TEXT
from app.llm.sanitize import strip_mechanics

router = APIRouter(prefix="/api/game", tags=["chat"])


class TurnRequest(BaseModel):
    """Body of POST /api/game/turn; empty text starts the adventure (first turn only)."""

    text: str = Field(default="", max_length=2000)


@router.post("/turn")
async def turn(body: TurnRequest, request: Request, user: UserDep, session: SessionDep) -> StreamingResponse:
    """Run one game turn and stream SSE events: card / delta / done / error."""
    settings = request.app.state.settings
    llm = request.app.state.llm
    if llm is None:
        raise HTTPException(status_code=503, detail="LLM не настроен: заполни LLM_API_KEY")
    character = await get_active_character(user, session)
    if character is None:
        raise HTTPException(status_code=404, detail="персонаж не создан")
    campaign = await get_active_campaign(user, session)
    if campaign.dead:
        raise HTTPException(status_code=409, detail="мир погиб: писать больше нельзя")
    if campaign.hardcore and character.hp <= 0:
        raise HTTPException(status_code=409, detail="твой герой погиб")
    text = body.text.strip()
    has_history = (
        await session.execute(select(Message.id).where(Message.campaign_id == campaign.id).limit(1))
    ).first() is not None
    if not text:
        if has_history:
            raise HTTPException(status_code=422, detail="пустой ход")
        text = INTRO_TEXT
    model = settings.narrator_model
    narrator_voice = (await get_user_settings(user, session)).tts_voice or settings.tts_model
    session.add(UsageEvent(user_id=user.id, kind="turn", amount=1))
    await session.commit()
    character_id, campaign_id = character.id, campaign.id
    sessionmaker = request.app.state.sessionmaker

    async def event_stream() -> AsyncIterator[str]:
        # Own session: the dependency's session may close before streaming ends.
        lock = request.app.state.turn_locks.setdefault(campaign_id, asyncio.Lock())
        if lock.locked():
            busy = {"type": "error", "detail": "рассказчик отвечает другому игроку — повтори чуть позже"}
            yield f"data: {json.dumps(busy, ensure_ascii=False)}\n\n"
            return
        async with lock:
            async with sessionmaker() as stream_session:
                stream_character = await stream_session.get(Character, character_id)
                stream_campaign = await stream_session.get(Campaign, campaign_id)
                # пока ждали, ход другого игрока мог закончить мир
                if stream_campaign.dead or (stream_campaign.hardcore and stream_character.hp <= 0):
                    over = {"type": "error", "detail": "герой погиб: писать больше нельзя"}
                    yield f"data: {json.dumps(over, ensure_ascii=False)}\n\n"
                    return
                try:
                    async for event in run_turn(
                        stream_session,
                        stream_campaign,
                        stream_character,
                        text,
                        llm,
                        model,
                        settings.economy_model,
                        narrator_voice,
                    ):
                        yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                except Exception as exc:
                    await stream_session.rollback()
                    yield f"data: {json.dumps({'type': 'error', 'detail': str(exc)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/history")
async def history(user: UserDep, session: SessionDep) -> dict:
    """Full chat history of the active slot for reload (newest last)."""
    campaign = await get_active_campaign(user, session)
    if campaign is None:
        return {"messages": []}
    rows = (
        (await session.execute(select(Message).where(Message.campaign_id == campaign.id).order_by(Message.id)))
        .scalars()
        .all()
    )
    return {
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "author": m.author,
                "content": strip_mechanics(m.content),
                "cards": m.cards,
                "speakers": list(dict.fromkeys(part["speaker"] for part in m.speech or [])),
                "created_at": m.created_at.isoformat(),
            }
            for m in rows
        ]
    }


@router.get("/last")
async def last_message(user: UserDep, session: SessionDep) -> dict:
    """Id of the newest message: cheap polling for other players' turns."""
    campaign = await get_active_campaign(user, session)
    if campaign is None:
        return {"id": 0}
    query = select(Message.id).where(Message.campaign_id == campaign.id).order_by(Message.id.desc()).limit(1)
    return {"id": (await session.execute(query)).scalar_one_or_none() or 0}

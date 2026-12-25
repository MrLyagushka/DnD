"""Chat API: SSE game turns, history and campaign settings."""

import json
from collections.abc import AsyncIterator
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import SessionDep, UserDep
from app.db.models import Campaign, Character, Message, User
from app.llm.narrator import run_turn
from app.llm.prompts import INTRO_TEXT
from app.llm.tools import strip_mechanics

router = APIRouter(prefix="/api/game", tags=["chat"])

MODEL_MODES = ("standard", "economy", "quality")


class TurnRequest(BaseModel):
    """Body of POST /api/game/turn; empty text starts the adventure (first turn only)."""

    text: str = Field(default="", max_length=2000)


class CampaignSettings(BaseModel):
    """Body of PUT /api/game/settings."""

    model_mode: Literal["standard", "economy", "quality"]


async def _get_character(user: User, session: AsyncSession) -> Character:
    character = (await session.execute(select(Character).where(Character.user_id == user.id))).scalar_one_or_none()
    if character is None:
        raise HTTPException(status_code=404, detail="персонаж не создан")
    return character


async def _get_or_create_campaign(user: User, session: AsyncSession) -> Campaign:
    campaign = (await session.execute(select(Campaign).where(Campaign.user_id == user.id))).scalar_one_or_none()
    if campaign is None:
        campaign = Campaign(user_id=user.id)
        session.add(campaign)
        await session.commit()
    return campaign


def _model_for_mode(settings, mode: str) -> str:
    return {"standard": settings.narrator_model, "economy": settings.economy_model, "quality": settings.quality_model}[
        mode
    ]


@router.post("/turn")
async def turn(body: TurnRequest, request: Request, user: UserDep, session: SessionDep) -> StreamingResponse:
    """Run one game turn and stream SSE events: card / delta / done / error."""
    settings = request.app.state.settings
    llm = request.app.state.llm
    if llm is None:
        raise HTTPException(status_code=503, detail="LLM не настроен: заполни LLM_API_KEY")
    character = await _get_character(user, session)
    campaign = await _get_or_create_campaign(user, session)
    text = body.text.strip()
    has_history = (
        await session.execute(select(Message.id).where(Message.campaign_id == campaign.id).limit(1))
    ).first() is not None
    if not text:
        if has_history:
            raise HTTPException(status_code=422, detail="пустой ход")
        text = INTRO_TEXT
    model = _model_for_mode(settings, campaign.model_mode)
    character_id, campaign_id = character.id, campaign.id
    sessionmaker = request.app.state.sessionmaker

    async def event_stream() -> AsyncIterator[str]:
        # Own session: the dependency's session may close before streaming ends.
        async with sessionmaker() as stream_session:
            stream_character = await stream_session.get(Character, character_id)
            stream_campaign = await stream_session.get(Campaign, campaign_id)
            try:
                async for event in run_turn(
                    stream_session, stream_campaign, stream_character, text, llm, model, settings.economy_model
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
    """Full chat history for reload (newest last)."""
    campaign = (await session.execute(select(Campaign).where(Campaign.user_id == user.id))).scalar_one_or_none()
    if campaign is None:
        return {"messages": [], "model_mode": "standard"}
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
                "content": strip_mechanics(m.content),
                "cards": m.cards,
                "created_at": m.created_at.isoformat(),
            }
            for m in rows
        ],
        "model_mode": campaign.model_mode,
    }


@router.put("/settings")
async def update_settings(body: CampaignSettings, user: UserDep, session: SessionDep) -> dict:
    """Switch the narrator model mode for the user's campaign."""
    await _get_character(user, session)
    campaign = await _get_or_create_campaign(user, session)
    campaign.model_mode = body.model_mode
    await session.commit()
    return {"model_mode": campaign.model_mode}

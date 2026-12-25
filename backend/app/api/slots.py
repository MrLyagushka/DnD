"""Game slots API: list, create, switch and delete a user's campaigns."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import SessionDep, UserDep, get_active_campaign, get_user_settings, set_active_campaign
from app.db.models import Campaign, Character, Character5e, Combat, Message, SceneSummary, User, WorldFact
from app.game.rules import ARCHETYPES

router = APIRouter(prefix="/api/slots", tags=["slots"])

MAX_SLOTS = 5


class SlotCreate(BaseModel):
    """Body of POST /api/slots (empty name gets an auto label)."""

    name: str = Field(default="", max_length=60)


async def _owned_campaign(user: User, session: AsyncSession, campaign_id: int) -> Campaign:
    campaign = await session.get(Campaign, campaign_id)
    if campaign is None or campaign.user_id != user.id:
        raise HTTPException(status_code=404, detail="игра не найдена")
    return campaign


async def _slot_info(campaign: Campaign, active_id: int | None, session: AsyncSession) -> dict:
    character = (
        await session.execute(select(Character).where(Character.campaign_id == campaign.id))
    ).scalar_one_or_none()
    last_played = (
        await session.execute(select(func.max(Message.created_at)).where(Message.campaign_id == campaign.id))
    ).scalar_one()
    return {
        "id": campaign.id,
        "name": campaign.name,
        "active": campaign.id == active_id,
        "character": (
            {
                "name": character.name,
                "archetype_name": ARCHETYPES[character.archetype].name,
                "level": character.level,
                "hp": character.hp,
                "max_hp": character.max_hp,
            }
            if character is not None
            else None
        ),
        "last_played": last_played.isoformat() if last_played else None,
    }


@router.get("")
async def list_slots(user: UserDep, session: SessionDep) -> dict:
    active = await get_active_campaign(user, session)
    campaigns = (
        (await session.execute(select(Campaign).where(Campaign.user_id == user.id).order_by(Campaign.id.desc())))
        .scalars()
        .all()
    )
    return {
        "slots": [await _slot_info(c, active.id if active else None, session) for c in campaigns],
        "max_slots": MAX_SLOTS,
    }


@router.post("", status_code=201)
async def create_slot(body: SlotCreate, user: UserDep, session: SessionDep) -> dict:
    count = (await session.execute(select(func.count(Campaign.id)).where(Campaign.user_id == user.id))).scalar_one()
    if count >= MAX_SLOTS:
        raise HTTPException(status_code=409, detail=f"достигнут лимит игр ({MAX_SLOTS}) — удали одну")
    campaign = Campaign(user_id=user.id, name=body.name.strip() or f"Кампания {count + 1}")
    session.add(campaign)
    await session.flush()
    await set_active_campaign(user, campaign.id, session)
    return await _slot_info(campaign, campaign.id, session)


@router.post("/{campaign_id}/select")
async def select_slot(campaign_id: int, user: UserDep, session: SessionDep) -> dict:
    await _owned_campaign(user, session, campaign_id)
    await set_active_campaign(user, campaign_id, session)
    return {"ok": True, "active_campaign_id": campaign_id}


@router.delete("/{campaign_id}")
async def delete_slot(campaign_id: int, user: UserDep, session: SessionDep) -> dict:
    campaign = await _owned_campaign(user, session, campaign_id)
    await session.execute(
        delete(Character5e).where(
            Character5e.character_id.in_(select(Character.id).where(Character.campaign_id == campaign_id))
        )
    )
    for model in (Combat, WorldFact, SceneSummary, Message, Character):
        await session.execute(delete(model).where(model.campaign_id == campaign_id))
    await session.delete(campaign)
    row = await get_user_settings(user, session)
    if row.active_campaign_id == campaign_id:
        row.active_campaign_id = None
    await session.commit()
    active = await get_active_campaign(user, session)
    return {"ok": True, "active_campaign_id": active.id if active else None}

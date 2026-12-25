"""Game API: rules metadata, character CRUD-lite and dice/check rolls."""

from dataclasses import asdict
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import SessionDep, UserDep, get_active_campaign, get_active_character, set_active_campaign
from app.api.slots import MAX_SLOTS
from app.db.models import Campaign, Character, User
from app.game.combat import xp_to_next
from app.game.dice import DiceError, roll_check, roll_dice
from app.game.rules import ABILITIES, ARCHETYPES, DIFFICULTIES, ability_modifier, new_character

router = APIRouter(prefix="/api", tags=["game"])


class CharacterCreate(BaseModel):
    """Body of POST /api/character."""

    name: str = Field(min_length=1, max_length=40)
    archetype: str
    backstory: str = Field(default="", max_length=1000)
    difficulty: str = "normal"


class RollRequest(BaseModel):
    """Body of POST /api/game/roll."""

    kind: Literal["check", "dice"] = "check"
    ability: str = "strength"
    dc: int = Field(default=10, ge=1, le=30)
    advantage: bool = False
    disadvantage: bool = False
    notation: str = Field(default="1d20", max_length=20)


def character_sheet(character: Character) -> dict:
    """Serialize a character with derived ability modifiers."""
    return {
        "id": character.id,
        "name": character.name,
        "archetype": character.archetype,
        "archetype_name": ARCHETYPES[character.archetype].name,
        "backstory": character.backstory,
        "difficulty": character.difficulty,
        "stats": character.stats,
        "modifiers": {key: ability_modifier(score) for key, score in character.stats.items()},
        "hp": character.hp,
        "max_hp": character.max_hp,
        "level": character.level,
        "xp": character.xp,
        "xp_to_next": xp_to_next(character.level),
        "abilities": character.abilities,
        "inventory": character.inventory,
    }


async def _get_character(user: User, session: AsyncSession) -> Character | None:
    return await get_active_character(user, session)


@router.get("/rules")
async def rules() -> dict:
    """Public metadata for the character-creation screen."""
    return {
        "abilities": ABILITIES,
        "difficulties": DIFFICULTIES,
        "archetypes": [asdict(a) for a in ARCHETYPES.values()],
    }


@router.post("/character", status_code=201)
async def create_character(body: CharacterCreate, user: UserDep, session: SessionDep) -> dict:
    """Create a character in the active empty slot (or start a new slot if none)."""
    try:
        fields = new_character(body.name, body.archetype, body.backstory, body.difficulty)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    campaign = await get_active_campaign(user, session)
    if campaign is not None:
        if await _get_character(user, session) is not None:
            raise HTTPException(status_code=409, detail="персонаж уже создан")
    else:
        count = (await session.execute(select(func.count(Campaign.id)).where(Campaign.user_id == user.id))).scalar_one()
        if count >= MAX_SLOTS:
            raise HTTPException(status_code=409, detail=f"достигнут лимит игр ({MAX_SLOTS}) — удали одну")
        campaign = Campaign(user_id=user.id, name=body.name)
        session.add(campaign)
        await session.flush()
        await set_active_campaign(user, campaign.id, session)
    character = Character(campaign_id=campaign.id, **fields)
    campaign.name = body.name
    session.add(character)
    await session.commit()
    return character_sheet(character)


@router.get("/character")
async def get_character(user: UserDep, session: SessionDep) -> dict:
    """Return the user's character sheet."""
    character = await _get_character(user, session)
    if character is None:
        raise HTTPException(status_code=404, detail="персонаж не создан")
    return character_sheet(character)


@router.post("/game/roll")
async def roll(body: RollRequest, user: UserDep, session: SessionDep) -> dict:
    """Roll an ability check (uses the character) or free dice notation."""
    try:
        if body.kind == "dice":
            return {"kind": "dice", "result": asdict(roll_dice(body.notation))}
        character = await _get_character(user, session)
        if character is None:
            raise HTTPException(status_code=404, detail="персонаж не создан")
        if body.ability not in ABILITIES:
            raise HTTPException(status_code=422, detail=f"неизвестная характеристика: {body.ability}")
        result = roll_check(
            ability=body.ability,
            modifier=ability_modifier(character.stats[body.ability]),
            dc=body.dc,
            difficulty=character.difficulty,
            advantage=body.advantage,
            disadvantage=body.disadvantage,
        )
        return {"kind": "check", "result": asdict(result), "ability_name": ABILITIES[body.ability]}
    except DiceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

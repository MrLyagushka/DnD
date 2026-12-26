"""Game API: rules metadata, character CRUD-lite and dice/check rolls."""

from dataclasses import asdict
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import SessionDep, UserDep, get_active_campaign, get_active_character, set_active_campaign
from app.api.slots import MAX_SLOTS
from app.api.story import take_pending_secret
from app.db.models import Campaign, Character, Character5e, User, WorldFact
from app.game.party import party_characters
from app.game.combat import xp_to_next
from app.game.quests import is_quest_key, quest_view
from app.game import npcs
from app.game.combat import armor_class
from app.game.dice import DiceError, roll_check, roll_dice
from app.game.rules import ABILITIES, ARCHETYPES, DIFFICULTIES, ability_modifier, new_character
from app.game.rules5e import (
    CLASSES,
    DRAGON_ANCESTRIES,
    POINT_BUY,
    RACES,
    SKILLS,
    SPELLS,
    SUBCLASSES,
    apply_race_bonuses,
    default_race_plus,
    new_5e_state,
    proficiency_bonus,
    race_traits,
    save_modifier,
    skill_modifier,
    spell_pick_counts,
    starting_hp_5e,
    subclass_features,
    subclass_grant_level,
    valid_point_buy,
    valid_race_plus,
    xp_to_next_5e,
)

router = APIRouter(prefix="/api", tags=["game"])


class CharacterCreate(BaseModel):
    """Body of POST /api/character."""

    name: str = Field(min_length=1, max_length=40)
    archetype: str
    backstory: str = Field(default="", max_length=1000)
    difficulty: str = "normal"
    system: Literal["demo", "5e"] = "demo"
    stats: dict[str, int] | None = None
    skills: list[str] | None = None
    race: str | None = None
    spells: list[str] | None = None
    subclass: str | None = None
    race_plus: list[str] | None = None
    ancestry: str | None = None
    story: str = Field(default="", max_length=4000)
    story_title: str = Field(default="", max_length=60)
    hardcore: bool = False


class AsiRequest(BaseModel):
    """Body of POST /api/character/asi: +2 to one ability (5e level-up reward)."""

    ability: str


class RollRequest(BaseModel):
    """Body of POST /api/game/roll."""

    kind: Literal["check", "dice"] = "check"
    ability: str = "strength"
    dc: int = Field(default=10, ge=1, le=30)
    advantage: bool = False
    disadvantage: bool = False
    notation: str = Field(default="1d20", max_length=20)


def character_sheet(character: Character, system: str = "demo", state5e: dict | None = None) -> dict:
    """Serialize a character with derived ability modifiers (+ 5e block for 5e games)."""
    # Порядок характеристик — как на листе (Сил, Лов, Тел, Инт, Мдр, Хар), а не как их прислал клиент
    stats = {key: character.stats[key] for key in ABILITIES if key in character.stats}
    sheet = {
        "id": character.id,
        "name": character.name,
        "archetype": character.archetype,
        "archetype_name": ARCHETYPES[character.archetype].name,
        "backstory": character.backstory,
        "difficulty": character.difficulty,
        "system": system,
        "stats": stats,
        "modifiers": {key: ability_modifier(score) for key, score in stats.items()},
        "hp": character.hp,
        "max_hp": character.max_hp,
        "level": character.level,
        "xp": character.xp,
        "xp_to_next": xp_to_next(character.level),
        "abilities": character.abilities,
        "inventory": character.inventory,
    }
    if system == "5e":
        sheet["ac"] = armor_class(character, (state5e or {}).get("subclass", ""))
        cls = CLASSES[character.archetype]
        sheet["xp_to_next"] = xp_to_next_5e(character.level, character.xp)
        sheet["class_name"] = cls["name"]
        sheet["proficiency_bonus"] = proficiency_bonus(character.level)
        sheet["casting_ability"] = cls["casting"]["ability"] if cls["casting"] else None
        if state5e is not None:
            order = list(ABILITIES)
            sheet["skills"] = [
                {
                    "key": key,
                    "name": name,
                    "ability": ability,
                    "ability_name": ABILITIES[ability],
                    "proficient": key in state5e["skills"],
                    "bonus": skill_modifier(character.stats, state5e, key, character.level),
                }
                for key, (name, ability) in sorted(SKILLS.items(), key=lambda s: (order.index(s[1][1]), s[1][0]))
            ]
            sheet["saves"] = {key: save_modifier(character.stats, state5e, key, character.level) for key in ABILITIES}
            sheet["saves_proficient"] = state5e["saves"]
            sheet["spell_slots"] = state5e["slots"]
            sheet["hit_dice"] = {
                "die": state5e["hit_dice"]["die"],
                "total": character.level,
                "spent": state5e["hit_dice"]["spent"],
            }
            sheet["pending_asi"] = state5e["pending_asi"]
            race = state5e.get("race", "")
            if race:
                ancestry = state5e.get("ancestry", "")
                race_name = RACES[race]["name"]
                if race == "dragonborn" and ancestry in DRAGON_ANCESTRIES:
                    race_name += f" ({DRAGON_ANCESTRIES[ancestry][0].lower()})"
                sheet["race_name"] = race_name
                sheet["race_traits"] = race_traits(race, ancestry)
            subclass = state5e.get("subclass", "")
            if subclass in SUBCLASSES.get(character.archetype, {}):
                sheet["subclass"] = {
                    "key": subclass,
                    "name": SUBCLASSES[character.archetype][subclass]["name"],
                    "grant_level": subclass_grant_level(character.archetype, subclass),
                    "features": subclass_features(character.archetype, subclass, character.level),
                }
            sheet["spells"] = [
                {"key": key, "name": SPELLS[key][0], "level": SPELLS[key][1]}
                for key in state5e.get("spells", [])
                if key in SPELLS
            ]
    return sheet


def world_flags(sheet: dict, campaign: Campaign) -> dict:
    """Состояние мира для клиента: хардкор, мир окончен, герой погиб."""
    return sheet | {
        "hardcore": bool(campaign.hardcore),
        "dead": bool(campaign.dead),
        "fallen": bool(campaign.hardcore) and sheet["hp"] <= 0,
    }


async def full_sheet(session: AsyncSession, character: Character, campaign: Campaign) -> dict:
    """Character sheet with the campaign system and (for 5e) the persisted 5e state."""
    state = None
    if campaign.system == "5e":
        row = (
            await session.execute(select(Character5e).where(Character5e.character_id == character.id))
        ).scalar_one_or_none()
        state = row.state if row is not None else None
    return world_flags(character_sheet(character, campaign.system, state), campaign)


async def _get_character(user: User, session: AsyncSession) -> Character | None:
    return await get_active_character(user, session)


@router.get("/rules")
async def rules() -> dict:
    """Public metadata for the character-creation screen."""
    return {
        "abilities": ABILITIES,
        "difficulties": DIFFICULTIES,
        "archetypes": [asdict(a) for a in ARCHETYPES.values()],
        "systems": {"demo": "Демо (лайт)", "5e": "DnD 5e (ядро)"},
        "skills": [{"key": key, "name": name, "ability": ability} for key, (name, ability) in SKILLS.items()],
        "classes": CLASSES,
        "point_buy": POINT_BUY,
        "spells": {
            key: {"name": name, "level": level, "classes": list(classes)}
            for key, (name, level, classes) in SPELLS.items()
        },
        "races": RACES,
        "subclasses": {
            archetype: {
                key: {
                    "name": sub["name"],
                    "grant_level": subclass_grant_level(archetype, key),
                    "features": [
                        {"level": level, "name": name, "description": description}
                        for level in sorted(sub["features"])
                        for name, description in sub["features"][level]
                    ],
                }
                for key, sub in subs.items()
            }
            for archetype, subs in SUBCLASSES.items()
        },
        "dragon_ancestries": {
            key: {"name": name, "damage": damage, "breath": breath}
            for key, (name, damage, breath) in DRAGON_ANCESTRIES.items()
        },
    }


@router.post("/character", status_code=201)
async def create_character(body: CharacterCreate, user: UserDep, session: SessionDep) -> dict:
    """Create a character in the active empty slot (or start a new slot if none)."""
    try:
        fields = new_character(body.name, body.archetype, body.backstory, body.difficulty)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if body.system == "5e":
        if body.stats is not None:
            if not valid_point_buy(body.stats):
                raise HTTPException(
                    status_code=422,
                    detail="характеристики: покупка очков SRD — значения 8–15, бюджет 27 очков",
                )
            fields["stats"] = dict(body.stats)
        race_plus = body.race_plus
        ancestry = body.ancestry or ""
        if race_plus is not None and body.race != "half_elf":
            raise HTTPException(status_code=422, detail="бонусы +1 на выбор доступны только полуэльфу")
        if body.ancestry is not None and body.race != "dragonborn":
            raise HTTPException(status_code=422, detail="драконий предок доступен только драконорождённому")
        if body.race:
            if body.race not in RACES:
                raise HTTPException(status_code=422, detail=f"неизвестная раса: {body.race}")
            if body.race == "half_elf":
                if race_plus is None:
                    race_plus = default_race_plus("half_elf")
                elif not valid_race_plus("half_elf", race_plus):
                    raise HTTPException(
                        status_code=422, detail="полуэльф: выбери 2 разные характеристики кроме Харизмы для +1"
                    )
            if body.race == "dragonborn":
                ancestry = body.ancestry or next(iter(DRAGON_ANCESTRIES))
                if ancestry not in DRAGON_ANCESTRIES:
                    raise HTTPException(status_code=422, detail=f"неизвестный драконий предок: {ancestry}")
            fields["stats"] = apply_race_bonuses(fields["stats"], body.race, race_plus)
        if body.skills is not None:
            allowed = CLASSES[body.archetype]["skills"]
            if len(body.skills) != 2 or len(set(body.skills)) != 2 or not set(body.skills) <= set(allowed):
                raise HTTPException(status_code=422, detail="выбери ровно 2 навыка из списка класса")
        if body.spells is not None:
            cantrips, spells = spell_pick_counts(body.archetype)
            if cantrips == 0 and spells == 0:
                raise HTTPException(status_code=422, detail="этот класс не колдует")
            chosen = body.spells
            ok = (
                len(set(chosen)) == len(chosen)
                and all(key in SPELLS and body.archetype in SPELLS[key][2] for key in chosen)
                and sum(SPELLS[key][1] == 0 for key in chosen) == cantrips
                and sum(SPELLS[key][1] == 1 for key in chosen) == spells
            )
            if not ok:
                raise HTTPException(
                    status_code=422,
                    detail=f"выбери {cantrips} фокуса и {spells} заклинания 1 круга из списка класса",
                )
        subclass = body.subclass or next(iter(SUBCLASSES[body.archetype]))
        if subclass not in SUBCLASSES[body.archetype]:
            raise HTTPException(status_code=422, detail=f"неизвестный подкласс: {subclass}")
        start_hp = starting_hp_5e(body.archetype, fields["stats"], subclass)
        fields["hp"] = fields["max_hp"] = start_hp
    campaign = await get_active_campaign(user, session)
    if campaign is not None:
        if await _get_character(user, session) is not None:
            raise HTTPException(status_code=409, detail="персонаж уже создан")
        others = await party_characters(session, campaign)
        if any(c.name.casefold() == fields["name"].casefold() for c in others):
            raise HTTPException(status_code=409, detail="это имя уже занято в партии")
        if campaign.user_id != user.id and body.system != campaign.system:
            raise HTTPException(status_code=422, detail="у кампании другая система правил")
        campaign.system = campaign.system if others else body.system
    else:
        count = (await session.execute(select(func.count(Campaign.id)).where(Campaign.user_id == user.id))).scalar_one()
        if count >= MAX_SLOTS:
            raise HTTPException(status_code=409, detail=f"достигнут лимит игр ({MAX_SLOTS}) — удали одну")
        campaign = Campaign(user_id=user.id, name=body.name, system=body.system)
        session.add(campaign)
        await session.flush()
        await set_active_campaign(user, campaign.id, session)
    character = Character(campaign_id=campaign.id, user_id=user.id, **fields)
    story = body.story.strip()
    secret = take_pending_secret(user.id)
    if campaign.user_id == user.id:  # гость не меняет завязку
        campaign.story = story
        campaign.dm_secret = secret if story else ""
        campaign.name = body.story_title.strip() or body.name
        campaign.hardcore = body.hardcore
    session.add(character)
    await session.flush()
    if body.system == "5e":
        session.add(
            Character5e(
                character_id=character.id,
                state=new_5e_state(
                    body.archetype,
                    body.skills,
                    body.race or "",
                    body.spells,
                    subclass=subclass,
                    race_plus=race_plus,
                    ancestry=ancestry,
                ),
            )
        )
    await session.commit()
    return await full_sheet(session, character, campaign)


@router.get("/character")
async def get_character(user: UserDep, session: SessionDep) -> dict:
    """Return the user's character sheet."""
    character = await _get_character(user, session)
    if character is None:
        raise HTTPException(status_code=404, detail="персонаж не создан")
    campaign = await get_active_campaign(user, session)
    return await full_sheet(session, character, campaign)


@router.post("/character/asi")
async def spend_asi(body: AsiRequest, user: UserDep, session: SessionDep) -> dict:
    """5e: потратить повышение характеристик (+2 к одной, максимум 20)."""
    character = await _get_character(user, session)
    campaign = await get_active_campaign(user, session)
    if character is None or campaign is None or campaign.system != "5e":
        raise HTTPException(status_code=404, detail="нет 5e-персонажа")
    row = (
        await session.execute(select(Character5e).where(Character5e.character_id == character.id))
    ).scalar_one_or_none()
    if row is None or row.state["pending_asi"] <= 0:
        raise HTTPException(status_code=409, detail="нет доступных повышений характеристик")
    if body.ability not in ABILITIES:
        raise HTTPException(status_code=422, detail=f"неизвестная характеристика: {body.ability}")
    if character.stats[body.ability] > 18:
        raise HTTPException(status_code=422, detail="характеристика уже на максимуме (20)")
    old_modifier = ability_modifier(character.stats[body.ability])
    character.stats = {**character.stats, body.ability: character.stats[body.ability] + 2}
    if body.ability == "constitution":
        # 5e: выросший модификатор Телосложения даёт +1 max HP за каждый уровень, задним числом
        gain = (ability_modifier(character.stats["constitution"]) - old_modifier) * character.level
        character.max_hp += gain
        if character.hp > 0:  # павшего повышение не поднимает
            character.hp += gain
    row.state = {**row.state, "pending_asi": row.state["pending_asi"] - 1}
    await session.commit()
    return await full_sheet(session, character, campaign)


@router.get("/game/quests")
async def quests(user: UserDep, session: SessionDep) -> dict:
    """Журнал заданий активной игры: цели и квесты из журнала мира."""
    campaign = await get_active_campaign(user, session)
    if campaign is None:
        return {"quests": []}
    rows = (
        await session.execute(select(WorldFact).where(WorldFact.campaign_id == campaign.id).order_by(WorldFact.id))
    ).scalars()
    return {"quests": [quest_view(row) for row in rows if is_quest_key(row.key)]}


@router.get("/game/npcs")
async def list_npcs(user: UserDep, session: SessionDep) -> dict:
    """Листы встреченных NPC активной игры."""
    campaign = await get_active_campaign(user, session)
    if campaign is None:
        return {"npcs": []}
    return {"npcs": [npcs.view(row) for row in await npcs.all_npcs(session, campaign.id)]}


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

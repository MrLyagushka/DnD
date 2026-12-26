"""Multiplayer: membership, party roster and party-aware tool execution.

The owner is campaigns.user_id; campaign_members holds guests only.
characters.user_id is NULL for pre-multiplayer (owner's) characters.
"""

import json

from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Campaign, CampaignMember, Character, Character5e, Combat, Message, WorldFact
from app.game.combat import restore_character, snapshot_character
from app.game.death import is_fallen, resolve_fall
from app.game.dice import roll_dice
from app.game.rules import ability_modifier
from app.llm.tools import execute_tool, tools_for

ACTOR_TOOLS = {"roll_check", "skill_check", "saving_throw", "apply_damage", "heal", "add_item", "remove_item",
               "player_attack", "enemy_attack", "cast_spell", "short_rest", "long_rest", "award_xp",
               "roll_loot", "spend_coins", "gm_override"}


async def is_member(session: AsyncSession, user_id: int, campaign: Campaign) -> bool:
    if campaign.user_id == user_id:
        return True
    query = select(CampaignMember.id).where(CampaignMember.campaign_id == campaign.id, CampaignMember.user_id == user_id)
    return (await session.execute(query)).first() is not None


async def user_character(session: AsyncSession, user_id: int, campaign: Campaign) -> Character | None:
    mine = Character.user_id == user_id
    if campaign.user_id == user_id:
        mine = or_(mine, Character.user_id.is_(None))
    query = select(Character).where(Character.campaign_id == campaign.id, mine)
    return (await session.execute(query)).scalar_one_or_none()


async def party_characters(session: AsyncSession, campaign: Campaign) -> list[Character]:
    """Characters of the owner and current guests (those who left are excluded)."""
    guests = select(CampaignMember.user_id).where(CampaignMember.campaign_id == campaign.id)
    query = select(Character).where(
        Character.campaign_id == campaign.id,
        or_(Character.user_id.is_(None), Character.user_id == campaign.user_id, Character.user_id.in_(guests)),
    ).order_by(Character.id)
    return list((await session.execute(query)).scalars())


def party_tools(system: str, multiplayer: bool) -> list[dict]:
    tools = tools_for(system)
    if not multiplayer:
        return tools
    actor = {"type": "string", "description": "Имя персонажа партии, которого касается действие "
             "(для enemy_attack — кого бьёт враг). По умолчанию текущий игрок."}
    result = []
    for tool in tools:
        fn = tool["function"]
        if fn["name"] in ACTOR_TOOLS:
            params = {**fn["parameters"], "properties": {**fn["parameters"]["properties"], "actor": actor}}
            tool = {**tool, "function": {**fn, "parameters": params}}
        result.append(tool)
    return result


async def party_prompt(session: AsyncSession, active: Character, party: list[Character]) -> str:
    lines = [
        "СОВМЕСТНАЯ ИГРА. Правило соло-кампании выше не действует: игроков несколько, все люди. "
        "Не говори и не решай ни за кого из них.",
        f"Ходит сейчас: {active.name}. Реплики игроков в истории подписаны именами.",
        "В инструментах указывай actor, если действие касается не текущего игрока. XP начисляй каждому (award_xp). "
        "В бою враги выбирают цели через enemy_attack с actor; участники из списка out выбыли.",
        "Листы остальных персонажей:",
    ]
    for c in party:
        if c.id == active.id:
            continue
        row = (await session.execute(select(Character5e).where(Character5e.character_id == c.id))).scalar_one_or_none()
        state = row.state if row else {}
        lines.append(json.dumps({
            "name": c.name, "class": c.archetype, "level": c.level, "hp": f"{c.hp}/{c.max_hp}", "stats": c.stats,
            "inventory": c.inventory, "spells": state.get("spells", []), "subclass": state.get("subclass", ""),
        }, ensure_ascii=False))
    return "\n".join(lines)


async def _combat(session: AsyncSession, campaign_id: int) -> Combat | None:
    return (await session.execute(select(Combat).where(Combat.campaign_id == campaign_id))).scalar_one_or_none()


async def party_tool(
    name: str, args: dict, active: Character, campaign: Campaign, session: AsyncSession, party: list[Character]
) -> tuple[dict, list[dict]]:
    """execute_tool for a party: picks the actor, keeps party combat state and handles deaths."""
    if campaign.dead and name != "update_world_fact":
        return {"error": "мир окончен: герои погибли, ничего изменить нельзя"}, []
    combat = await _combat(session, campaign.id)
    multi = len(party) > 1 or bool(combat and combat.state.get("party"))
    by_name = {c.name.casefold(): c for c in party}
    actor = active
    wanted = str(args.get("actor") or "").strip()
    if multi and name in ACTOR_TOOLS and wanted:
        actor = by_name.get(wanted.casefold())
        if actor is None:
            return {"error": f"нет такого персонажа: {wanted}. Партия: {', '.join(c.name for c in party)}"}, []

    if multi and combat and not combat.state.get("party"):  # соло-бой, к которому присоединился гость
        owner = next((c for c in party if c.user_id in (None, campaign.user_id)), party[0])
        snapshots = {str(c.id): snapshot_character(c) for c in party} | {str(owner.id): combat.snapshot}
        fallen = [c.name for c in party if is_fallen(campaign, c)]
        combat.state = {**combat.state, "party": [c.name for c in party], "out": fallen}
        combat.snapshot = snapshots
    out = list(combat.state.get("out", [])) if combat else []
    if name == "enemy_attack" and multi and (actor.name in out or actor.hp <= 0):
        standing = [c for c in party if c.name not in out and c.hp > 0]
        if wanted or not standing:
            return {"error": f"{actor.name} уже повержен, выбери другую цель"}, []
        actor = standing[0]
    if name in ("enemy_attack", "apply_damage") and actor.hp <= 0:
        return {"error": f"{actor.name} уже повержен, урон не наносится"}, []
    if name != "gm_override" and name in ACTOR_TOOLS and is_fallen(campaign, actor):
        return {"error": f"{actor.name} погиб навсегда"}, []
    if name in ("player_attack", "cast_spell") and actor.name in out:
        return {"error": f"{actor.name} выбыл из боя"}, []
    if name == "start_combat" and isinstance(args.get("enemies"), list):
        names = (str(e.get("name", "")).strip().casefold() for e in args["enemies"] if isinstance(e, dict))
        if any(n in by_name for n in names):
            return {"error": "имя врага совпадает с именем персонажа партии"}, []

    hp_before = actor.hp
    result, card = await execute_tool(name, args, actor, campaign, session)
    cards = [card] if card is not None else []
    if "error" in result:
        return result, cards
    after = await _combat(session, campaign.id)

    if name == "start_combat" and after is not None and multi:
        others = [
            (c.name, roll_dice("1d20").total + ability_modifier(c.stats["dexterity"]))
            for c in party
            if c.id != actor.id
        ]
        # порядок бросков врагов уже зафиксирован; сопартийцы добавляются после инициатора
        order = list(after.state["order"])
        at = order.index(actor.name) + 1
        order[at:at] = [n for n, _ in sorted(others, key=lambda pair: -pair[1])]
        fallen = [c.name for c in party if is_fallen(campaign, c)]
        after.state = {**after.state, "order": order, "party": [c.name for c in party], "out": fallen}
        after.snapshot = {str(c.id): snapshot_character(c) for c in party}
        result = {**result, "order": order}
        cards = [{**card, "order": order}]
    elif combat is not None and after is None and multi:
        for c in party:  # бой окончен: выбывшие приходят в себя (в хардкоре мёртвые — нет)
            if not is_fallen(campaign, c):
                c.hp = max(1, c.hp)
    elif after is not None and after.state.get("party") and actor.hp > 0 and actor.name in out:
        after.state = {**after.state, "out": [n for n in after.state["out"] if n != actor.name]}

    if hp_before > 0 and actor.hp <= 0:
        extra, death = await resolve_fall(session, campaign, actor, party, after)
        result = {**result, **extra}
        if death is not None:
            cards.append(death)

    if multi:
        result = {**result, "actor_character": actor.name}
        cards = [
            {**c, "reason": f"{actor.name}: {c['reason']}".rstrip(": ")} if c.get("reason") is not None else c
            for c in cards
        ]
    return result, cards


def _gone_key(character: Character) -> str:
    return f"выбыл_{character.id}"


async def leave_party(session: AsyncSession, user_id: int, campaign: Campaign) -> None:
    """Гость уходит: костлявая рука забирает героя, а игра продолжается без него."""
    character = await user_character(session, user_id, campaign)
    await session.execute(
        delete(CampaignMember).where(CampaignMember.campaign_id == campaign.id, CampaignMember.user_id == user_id)
    )
    started = (
        await session.execute(select(Message.id).where(Message.campaign_id == campaign.id).limit(1))
    ).first() is not None
    if character is not None and started:
        name = character.name
        session.add(
            Message(
                campaign_id=campaign.id,
                role="assistant",
                content=f"Появляется костлявая рука и забирает {name}. Все в шоке.",
                cards=[],
            )
        )
        # факт в журнале — чтобы рассказчик не забыл об этом, когда сцена уйдёт из истории
        session.add(
            WorldFact(
                campaign_id=campaign.id,
                key=_gone_key(character),
                fact=f"Костлявая рука забрала {name}. Этого героя в сцене нет: не обращайся к нему и не говори за него.",
            )
        )
        await _drop_from_combat(session, campaign, character)
        rest = await party_characters(session, campaign)
        if campaign.hardcore and rest and all(c.hp <= 0 for c in rest):
            campaign.dead = True
    await session.commit()


async def _drop_from_combat(session: AsyncSession, campaign: Campaign, gone: Character) -> None:
    combat = await _combat(session, campaign.id)
    if combat is None or not combat.state.get("party"):
        return
    name = gone.name
    state = dict(combat.state)
    for field in ("order", "party", "out"):
        state[field] = [n for n in state.get(field, []) if n != name]
    combat.state = state
    combat.snapshot = {k: v for k, v in combat.snapshot.items() if k != str(gone.id)}
    party = await party_characters(session, campaign)
    if party and all(c.name in state["out"] for c in party):  # на ногах никого не осталось
        for c in party:
            if str(c.id) in combat.snapshot:
                restore_character(c, combat.snapshot[str(c.id)])
            c.hp = max(1, c.hp)
        await session.delete(combat)


async def return_to_party(session: AsyncSession, user_id: int, campaign: Campaign) -> None:
    character = await user_character(session, user_id, campaign)
    if character is None:
        return
    gone = await session.execute(
        delete(WorldFact).where(WorldFact.campaign_id == campaign.id, WorldFact.key == _gone_key(character))
    )
    if gone.rowcount:
        session.add(
            Message(
                campaign_id=campaign.id,
                role="assistant",
                content=f"Костлявая рука возвращает {character.name}. Герой снова с отрядом.",
                cards=[],
            )
        )

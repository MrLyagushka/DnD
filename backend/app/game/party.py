"""Multiplayer: membership, party roster and party-aware tool execution.

The owner is campaigns.user_id; campaign_members holds guests only.
characters.user_id is NULL for pre-multiplayer (owner's) characters.
"""

import json

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Campaign, CampaignMember, Character, Character5e, Combat
from app.game.combat import restore_character, snapshot_character
from app.game.dice import roll_dice
from app.game.rules import ability_modifier
from app.llm.tools import execute_tool, tools_for

ACTOR_TOOLS = {"roll_check", "skill_check", "saving_throw", "apply_damage", "heal", "add_item", "remove_item",
               "player_attack", "enemy_attack", "cast_spell", "short_rest", "long_rest", "award_xp"}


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


async def party_tool(name: str, args: dict, active: Character, campaign: Campaign, session: AsyncSession,
                     party: list[Character]) -> tuple[dict, dict | None]:
    """execute_tool for a party: picks the actor and keeps party combat state."""
    combat = await _combat(session, campaign.id)
    if len(party) < 2 and not (combat and combat.state.get("party")):
        return await execute_tool(name, args, active, campaign, session)
    by_name = {c.name.casefold(): c for c in party}
    actor = active
    wanted = str(args.get("actor") or "").strip()
    if name in ACTOR_TOOLS and wanted:
        actor = by_name.get(wanted.casefold())
        if actor is None:
            return {"error": f"нет такого персонажа: {wanted}. Партия: {', '.join(c.name for c in party)}"}, None

    if combat and not combat.state.get("party"):  # соло-бой, к которому присоединился гость
        owner = next((c for c in party if c.user_id in (None, campaign.user_id)), party[0])
        snapshots = {str(c.id): snapshot_character(c) for c in party} | {str(owner.id): combat.snapshot}
        combat.state = {**combat.state, "party": [c.name for c in party], "out": []}
        combat.snapshot = snapshots
    out = list(combat.state.get("out", [])) if combat else []
    if combat and name in ("player_attack", "cast_spell") and actor.name in out:
        return {"error": f"{actor.name} выбыл из боя"}, None
    if combat and name == "enemy_attack" and actor.name in out:
        standing = [c for c in party if c.name not in out]
        if wanted or not standing:
            return {"error": f"{actor.name} уже выбыл, выбери другую цель"}, None
        actor = standing[0]
    if name == "start_combat" and isinstance(args.get("enemies"), list):
        if any(str(e.get("name", "")).strip().casefold() in by_name for e in args["enemies"] if isinstance(e, dict)):
            return {"error": "имя врага совпадает с именем персонажа партии"}, None

    result, card = await execute_tool(name, args, actor, campaign, session)
    if "error" in result:
        return result, card
    after = await _combat(session, campaign.id)

    if name == "start_combat" and after is not None:
        others = [(c.name, roll_dice("1d20").total + ability_modifier(c.stats["dexterity"]))
                  for c in party if c.id != actor.id]
        # порядок бросков врагов уже зафиксирован; сопартийцы добавляются после инициатора
        order = list(after.state["order"])
        at = order.index(actor.name) + 1
        order[at:at] = [n for n, _ in sorted(others, key=lambda pair: -pair[1])]
        after.state = {**after.state, "order": order, "party": [c.name for c in party], "out": []}
        after.snapshot = {str(c.id): snapshot_character(c) for c in party}
        result = {**result, "order": order}
        card = {**card, "order": order}
    elif combat is not None and after is None:
        for c in party:  # бой окончен: выбывшие приходят в себя
            c.hp = max(1, c.hp)
    elif after is not None and after.state.get("party"):
        if actor.hp <= 0 and actor.name not in out:
            out.append(actor.name)
        elif actor.hp > 0 and actor.name in out:
            out.remove(actor.name)
        if all(c.name in out for c in party):
            for c in party:
                if str(c.id) in after.snapshot:
                    restore_character(c, after.snapshot[str(c.id)])
                c.hp = max(1, c.hp)
            await session.delete(after)
            result = {**result, "party_dead": True, "hint": "партия пала: все откатаны к началу боя, опиши поражение"}
        else:
            after.state = {**after.state, "out": out}
            if actor.name in out:
                result = {**result, "out": out, "hint": f"{actor.name} выбыл, бой продолжается"}

    result = {**result, "actor_character": actor.name}
    if card is not None and card.get("reason") is not None:
        card = {**card, "reason": f"{actor.name}: {card['reason']}".rstrip(": ")}
    return result, card

"""Падение героя: единственное место, где код решает, что кто-то умер.

Вызывается только когда урон в этом вызове опустил HP с положительного до нуля —
промах или лечение смерть вызвать не могут.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Campaign, Character, Combat
from app.game import npcs
from app.game.combat import restore_character


def is_fallen(campaign: Campaign, character: Character) -> bool:
    """Окончательно мёртв: только в хардкоре."""
    return bool(campaign.hardcore) and character.hp <= 0


async def resolve_fall(
    session: AsyncSession, campaign: Campaign, actor: Character, party: list[Character], combat: Combat | None
) -> tuple[dict, dict | None]:
    """Вернуть (добавку к результату инструмента, карточку смерти или None)."""
    card = {"kind": "death", "actor": actor.name, "hp": 0, "max_hp": actor.max_hp}
    in_party = len(party) > 1 or bool(combat and combat.state.get("party"))
    everyone = party if in_party else [actor]

    if combat is not None and in_party:
        out = list(combat.state.get("out", []))
        if actor.name not in out:
            out.append(actor.name)
        combat.state = {**combat.state, "out": out}
    wiped = all(c.hp <= 0 or (combat is not None and c.name in combat.state.get("out", [])) for c in everyone)

    if campaign.hardcore:
        if not wiped:
            hint = f"{actor.name} погиб навсегда (хардкор). Остальные продолжают."
            return {"hint": hint}, card | {"hardcore": True}
        campaign.dead = True
        if combat is not None:
            await session.delete(combat)
        hint = "ХАРДКОР: все герои погибли, мир окончен. Опиши гибель в 2–3 предложениях и больше ничего не делай."
        return {"player_dead": True, "combat_over": True, "hint": hint}, card | {"hardcore": True, "world_over": True}

    if combat is None:  # вне боя без хардкора: штраф и лечение назначает мастер
        return {}, None
    if not wiped:
        return {"out": combat.state["out"], "hint": f"{actor.name} выбыл, бой продолжается"}, None

    if in_party:
        for c in party:
            if str(c.id) in combat.snapshot:
                restore_character(c, combat.snapshot[str(c.id)])
            c.hp = max(1, c.hp)
    else:
        restore_character(actor, combat.snapshot)
    await npcs.rollback_enemies(session, campaign.id, combat.state["enemies"])
    await session.delete(combat)
    data = {
        "player_dead": True,
        "party_dead": in_party,
        "combat_over": True,
        "hp": actor.hp,
        "max_hp": actor.max_hp,
        "hint": "герои пали; код откатил их к началу боя — опиши поражение и назначь нарративный штраф "
        "(remove_item / update_world_fact)",
    }
    return data, card | {"hp": actor.hp}

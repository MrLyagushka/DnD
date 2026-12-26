"""Учёт NPC: у каждого свой лист (HP, КД, характеристики, вещи), числа ведёт код."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Npc
from app.game import srd
from app.game.rules import ABILITIES

DEFAULT_TEMPLATE = "commoner"


def key_of(name: str) -> str:
    return " ".join(name.casefold().replace("ё", "е").split())[:40]


async def all_npcs(session: AsyncSession, campaign_id: int) -> list[Npc]:
    query = select(Npc).where(Npc.campaign_id == campaign_id).order_by(Npc.updated_at.desc(), Npc.id.desc())
    return list((await session.execute(query)).scalars())


async def find(session: AsyncSession, campaign_id: int, name: str) -> Npc | None:
    query = select(Npc).where(Npc.campaign_id == campaign_id, Npc.key == key_of(name))
    return (await session.execute(query)).scalar_one_or_none()


def _touch(row: Npc, data: dict) -> None:
    row.data = data
    row.updated_at = datetime.now(UTC).replace(tzinfo=None)


async def ensure(session: AsyncSession, campaign_id: int, name: str, template: str = "") -> Npc:
    """Найти NPC или завести по статблоку (по умолчанию — обыватель)."""
    row = await find(session, campaign_id, name)
    if row is not None:
        return row
    key = srd.find_monster(template or name) or DEFAULT_TEMPLATE
    block = srd.MONSTERS[key]
    data = {
        "name": name.strip()[:40],
        "role": "",
        "attitude": "",
        "notes": "",
        "template": block["name"],
        "hp": block["hp"],
        "max_hp": block["hp"],
        "ac": block["ac"],
        "stats": dict(block["stats"]),
        "inventory": [],
    }
    row = Npc(campaign_id=campaign_id, key=key_of(name), data=data)
    session.add(row)
    await session.flush()
    return row


async def update(session: AsyncSession, campaign_id: int, args: dict) -> dict:
    """Инструмент set_npc."""
    name = str(args.get("name", "")).strip()[:40]
    if not name:
        raise ValueError("нужно имя NPC")
    row = await ensure(session, campaign_id, name, str(args.get("template", "")))
    data = dict(row.data)
    for field in ("role", "attitude", "notes"):
        if args.get(field):
            data[field] = str(args[field]).strip()[:300]
    if delta := int(args.get("hp_delta", 0)):
        if data["hp"] <= 0:
            raise ValueError(f"{data['name']} мёртв")
        data["hp"] = max(0, min(data["max_hp"], data["hp"] + delta))
    inventory = list(data["inventory"])
    if item := str(args.get("add_item", "")).strip()[:60]:
        inventory.append(item)
    if item := str(args.get("remove_item", "")).strip()[:60]:
        if item not in inventory:
            raise ValueError(f"у {data['name']} нет «{item}»")
        inventory.remove(item)
    data["inventory"] = inventory
    _touch(row, data)
    return data


async def dead_names(session: AsyncSession, campaign_id: int) -> set[str]:
    return {row.key for row in await all_npcs(session, campaign_id) if row.data["hp"] <= 0}


async def join_fight(session: AsyncSession, campaign_id: int, enemies: list[dict]) -> None:
    """Связать врагов с листами NPC: раненый остаётся раненым."""
    for enemy in enemies:
        row = await ensure(session, campaign_id, enemy["name"], enemy.get("monster", ""))
        if row.data["hp"] < row.data["max_hp"]:  # ранен раньше
            enemy["hp"] = min(row.data["hp"], enemy["max_hp"])
        # боевые числа становятся числами листа
        _touch(row, {**row.data, "hp": enemy["hp"], "max_hp": enemy["max_hp"], "ac": enemy["ac"]})
        enemy["start_hp"] = enemy["hp"]


async def set_hp(session: AsyncSession, campaign_id: int, name: str, hp: int) -> None:
    row = await find(session, campaign_id, name)
    if row is not None:
        _touch(row, {**row.data, "hp": max(0, hp)})


async def rollback_enemies(session: AsyncSession, campaign_id: int, enemies: list[dict]) -> None:
    for enemy in enemies:
        if "start_hp" in enemy:
            await set_hp(session, campaign_id, enemy["name"], enemy["start_hp"])


def view(row: Npc) -> dict:
    """Для игрока: всё, кроме заметок мастера."""
    data = {k: v for k, v in row.data.items() if k not in ("notes", "template")}
    data["stats"] = {key: row.data["stats"][key] for key in ABILITIES}
    return data


async def prompt_block(session: AsyncSession, campaign_id: int) -> str:
    rows = (await all_npcs(session, campaign_id))[:15]
    if not rows:
        return ""
    lines = []
    for row in rows:
        d = row.data
        state = "МЁРТВ" if d["hp"] <= 0 else f"HP {d['hp']}/{d['max_hp']}, КД {d['ac']}"
        extra = "; ".join(filter(None, [d["role"], d["attitude"], ", ".join(d["inventory"]), d["notes"]]))
        lines.append(f"- {d['name']}: {state}" + (f"; {extra}" if extra else ""))
    return "NPC (учёт ведёт код, не противоречь; мёртвые не действуют):\n" + "\n".join(lines)

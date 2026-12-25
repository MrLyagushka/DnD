"""Narrator tools: schemas for the LLM and code-side execution.

All dice and arithmetic happen here, never in the model: the LLM only
chooses which check to call and with what DC, then narrates the result.
"""

import json
import re
from dataclasses import asdict

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Campaign, Character, Combat, WorldFact
from app.game.combat import award_xp, player_defense, restore_character, snapshot_character, validate_enemies
from app.game.dice import DiceError, roll_check, roll_dice
from app.game.rules import ABILITIES, DC_SHIFT, ability_modifier

TOOLS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "roll_check",
            "description": "Проверка характеристики игрока: d20 + модификатор против DC. Вызови, когда исход действия игрока неочевиден. Результат бросает код — никогда не выдумывай числа сам.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ability": {"type": "string", "enum": list(ABILITIES), "description": "Характеристика"},
                    "dc": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 30,
                        "description": "Сложность: 10 легко, 15 средне, 20 трудно",
                    },
                    "advantage": {"type": "boolean", "description": "Преимущество (два d20, берётся лучший)"},
                    "disadvantage": {"type": "boolean", "description": "Помеха (два d20, берётся худший)"},
                    "reason": {"type": "string", "description": "Что проверяем, кратко"},
                },
                "required": ["ability", "dc"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "roll_damage",
            "description": "Бросок урона или лечения в нотации NdM+K (например 1d8+2). Только бросок — чтобы изменить HP, вызови apply_damage или heal.",
            "parameters": {
                "type": "object",
                "properties": {
                    "notation": {"type": "string", "description": "Нотация кубиков, например 2d6+1"},
                    "reason": {"type": "string", "description": "Источник урона, кратко"},
                },
                "required": ["notation"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "apply_damage",
            "description": "Нанести игроку урон (уменьшить HP). Вызывай после roll_damage с выпавшим total.",
            "parameters": {
                "type": "object",
                "properties": {
                    "amount": {"type": "integer", "minimum": 0, "maximum": 1000},
                    "reason": {"type": "string"},
                },
                "required": ["amount"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "heal",
            "description": "Вылечить игрока (увеличить HP, не выше максимума).",
            "parameters": {
                "type": "object",
                "properties": {
                    "amount": {"type": "integer", "minimum": 0, "maximum": 1000},
                    "reason": {"type": "string"},
                },
                "required": ["amount"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_item",
            "description": "Добавить предмет в инвентарь игрока (найден, куплен, подарен).",
            "parameters": {
                "type": "object",
                "properties": {"item": {"type": "string", "maxLength": 60}},
                "required": ["item"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "remove_item",
            "description": "Убрать предмет из инвентаря игрока (потрачен, потерян, отдан).",
            "parameters": {
                "type": "object",
                "properties": {"item": {"type": "string", "maxLength": 60}},
                "required": ["item"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "start_combat",
            "description": "Начать бой: код создаёт врагов с HP и бросает инициативу. Вызывай, когда начинается явная схватка. Слабый враг: hp 4–8, урон 1d4–1d6, ac 10–12, атака 2–3; сильный: hp 12–20, урон 1d8+2, ac 14–16, атака 4–5.",
            "parameters": {
                "type": "object",
                "properties": {
                    "enemies": {
                        "type": "array",
                        "minItems": 1,
                        "maxItems": 6,
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string", "maxLength": 40},
                                "hp": {"type": "integer", "minimum": 1, "maximum": 200},
                                "damage": {"type": "string", "description": "Нотация урона врага, например 1d6+1"},
                                "ac": {
                                    "type": "integer",
                                    "minimum": 6,
                                    "maximum": 25,
                                    "description": "Класс доспеха (сложность попадания), обычно 10–16",
                                },
                                "attack": {
                                    "type": "integer",
                                    "minimum": 0,
                                    "maximum": 10,
                                    "description": "Бонус атаки врага, обычно 2–5",
                                },
                            },
                            "required": ["name", "hp", "damage"],
                        },
                    },
                    "reason": {"type": "string", "description": "Из-за чего схватка, кратко"},
                },
                "required": ["enemies"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "player_attack",
            "description": "Атака игрока по врагу в бою: код бросает d20+модификатор против AC врага и урон. Используй вместо roll_check+roll_damage, когда игрок атакует в бою.",
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {"type": "string", "description": "Имя врага из списка боя"},
                    "ability": {
                        "type": "string",
                        "enum": ["strength", "dexterity", "intelligence"],
                        "description": "Чем атакует: сила (ближний бой), ловкость (дальний/скрытный), интеллект (магия)",
                    },
                    "damage": {"type": "string", "description": "Нотация урона оружия/заклинания, например 1d8+3"},
                    "advantage": {"type": "boolean", "description": "Преимущество"},
                    "disadvantage": {"type": "boolean", "description": "Помеха"},
                },
                "required": ["target", "damage"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "enemy_attack",
            "description": "Ход врага в бою: код бросает его атаку против защиты игрока и урон. Вызывай для каждого живого врага после действия игрока. Если HP игрока станет 0 — код сам откатит персонажа к началу боя.",
            "parameters": {
                "type": "object",
                "properties": {"enemy": {"type": "string", "description": "Имя врага"}},
                "required": ["enemy"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "end_combat",
            "description": "Завершить бой без победы (побег, перемирие, враги сдались). При победе бой заканчивается сам после последней атаки.",
            "parameters": {
                "type": "object",
                "properties": {"reason": {"type": "string", "description": "Чем закончился бой"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "award_xp",
            "description": "Наградить игрока опытом за победу, квест или находку. Уровень повышает код (порог level*100 XP, +3 max HP за уровень). За врага 25–50 XP по опасности, за квест 50–150.",
            "parameters": {
                "type": "object",
                "properties": {
                    "amount": {"type": "integer", "minimum": 1, "maximum": 1000},
                    "reason": {"type": "string", "description": "За что награда, кратко"},
                },
                "required": ["amount"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_world_fact",
            "description": "Записать/обновить факт мира в журнале: квесты, NPC, обещания, важные события. Ключ — короткий идентификатор (например npc_трактирщик), значение — 1–2 предложения.",
            "parameters": {
                "type": "object",
                "properties": {
                    "key": {"type": "string", "maxLength": 64},
                    "fact": {"type": "string", "maxLength": 500},
                },
                "required": ["key", "fact"],
            },
        },
    },
]


async def _get_combat(session: AsyncSession, campaign_id: int) -> Combat | None:
    return (await session.execute(select(Combat).where(Combat.campaign_id == campaign_id))).scalar_one_or_none()


async def execute_tool(
    name: str, args: dict, character: Character, campaign: Campaign, session: AsyncSession
) -> tuple[dict, dict | None]:
    """Execute a narrator tool; return (result for the LLM, card for the UI).

    Mutations are flushed by the caller's commit at the end of the turn.
    Unknown tools and bad arguments return {"error": ...} so the model can react.
    """
    try:
        if name == "roll_check":
            ability = args.get("ability", "")
            if ability not in ABILITIES:
                return {"error": f"неизвестная характеристика: {ability}"}, None
            result = roll_check(
                ability=ability,
                modifier=ability_modifier(character.stats[ability]),
                dc=int(args.get("dc", 10)),
                difficulty=character.difficulty,
                advantage=bool(args.get("advantage", False)),
                disadvantage=bool(args.get("disadvantage", False)),
            )
            data = asdict(result) | {"ability_name": ABILITIES[ability], "reason": args.get("reason", "")}
            return data, {"kind": "check", **data}

        if name == "roll_damage":
            result = roll_dice(args.get("notation", ""))
            data = asdict(result) | {"reason": args.get("reason", "")}
            return data, {"kind": "damage", **data}

        if name in ("apply_damage", "heal"):
            amount = int(args.get("amount", 0))
            if not 0 <= amount <= 1000:
                return {"error": "amount: от 0 до 1000"}, None
            delta = -amount if name == "apply_damage" else amount
            character.hp = max(0, min(character.max_hp, character.hp + delta))
            data = {"hp": character.hp, "max_hp": character.max_hp, "delta": delta, "reason": args.get("reason", "")}
            return data, {"kind": "hp", **data}

        if name in ("add_item", "remove_item"):
            item = str(args.get("item", "")).strip()[:60]
            if not item:
                return {"error": "пустое название предмета"}, None
            if name == "add_item":
                character.inventory = [*character.inventory, item]
            else:
                if item not in character.inventory:
                    return {"error": f"предмета нет в инвентаре: {item}"}, None
                inventory = list(character.inventory)
                inventory.remove(item)
                character.inventory = inventory
            data = {"item": item, "inventory": character.inventory}
            return data, {"kind": "item", "action": "add" if name == "add_item" else "remove", "item": item}

        if name == "start_combat":
            if await _get_combat(session, campaign.id) is not None:
                return {"error": "бой уже идёт"}, None
            enemies = validate_enemies(args.get("enemies"), character.name)
            player_init = roll_dice("1d20").total + ability_modifier(character.stats["dexterity"])
            inits = [(character.name, player_init)] + [(e["name"], roll_dice("1d20").total) for e in enemies]
            order = [n for n, _ in sorted(inits, key=lambda pair: -pair[1])]
            state = {"enemies": enemies, "order": order}
            session.add(Combat(campaign_id=campaign.id, state=state, snapshot=snapshot_character(character)))
            data = {
                "enemies": [{"name": e["name"], "hp": e["hp"], "max_hp": e["max_hp"]} for e in enemies],
                "order": order,
                "reason": args.get("reason", ""),
            }
            return data, {"kind": "combat_start", **data}

        if name == "player_attack":
            combat = await _get_combat(session, campaign.id)
            if combat is None:
                return {"error": "нет активного боя"}, None
            enemies = [dict(e) for e in combat.state["enemies"]]
            target_name = str(args.get("target", "")).strip()
            enemy = next((e for e in enemies if e["name"] == target_name and e["hp"] > 0), None)
            if enemy is None:
                alive = ", ".join(e["name"] for e in enemies if e["hp"] > 0)
                return {"error": f"нет такого живого врага: {target_name} (живые: {alive})"}, None
            ability = args.get("ability", "strength")
            if ability not in ("strength", "dexterity", "intelligence"):
                return {"error": f"неизвестная характеристика атаки: {ability}"}, None
            check = roll_check(
                ability=ability,
                modifier=ability_modifier(character.stats[ability]),
                dc=enemy["ac"],
                difficulty=character.difficulty,
                advantage=bool(args.get("advantage", False)),
                disadvantage=bool(args.get("disadvantage", False)),
            )
            notation = str(args.get("damage", "1d6"))
            damage = None
            if check.success:
                damage = roll_dice(notation).total * (2 if check.critical else 1)
                enemy["hp"] = max(0, enemy["hp"] - damage)
            # JSON-колонка не отслеживает мутации вложенных dict — переприсваиваем state целиком.
            combat.state = {**combat.state, "enemies": enemies}
            combat_over = all(e["hp"] <= 0 for e in enemies)
            if combat_over:
                await session.delete(combat)
            data = {
                "target": enemy["name"],
                "kept": check.kept,
                "modifier": check.modifier,
                "total": check.total,
                "ac": check.dc,
                "hit": check.success,
                "critical": check.critical,
                "fumble": check.fumble,
                "damage": damage,
                "notation": notation,
                "target_hp": enemy["hp"],
                "target_max_hp": enemy["max_hp"],
                "defeated": enemy["hp"] <= 0,
                "combat_over": combat_over,
            }
            card = {"kind": "attack", **data}
            if combat_over:
                data["hint"] = "все враги повержены — бой окончен; вызови award_xp за победу"
            return data, card

        if name == "enemy_attack":
            combat = await _get_combat(session, campaign.id)
            if combat is None:
                return {"error": "нет активного боя"}, None
            enemy_name = str(args.get("enemy", "")).strip()
            enemy = next((e for e in combat.state["enemies"] if e["name"] == enemy_name and e["hp"] > 0), None)
            if enemy is None:
                return {"error": f"нет такого живого врага: {enemy_name}"}, None
            kept = roll_dice("1d20").total
            defense = player_defense(character) - DC_SHIFT[character.difficulty]
            hit = kept == 20 or (kept != 1 and kept + enemy["attack"] >= defense)
            damage = None
            if hit:
                damage = roll_dice(enemy["damage"]).total * (2 if kept == 20 else 1)
                character.hp = max(0, character.hp - damage)
            if character.hp <= 0:
                restore_character(character, combat.snapshot)
                await session.delete(combat)
                data = {
                    "player_dead": True,
                    "combat_over": True,
                    "hp": character.hp,
                    "max_hp": character.max_hp,
                    "hint": "игрок пал; код откатил персонажа к началу боя — опиши поражение и назначь "
                    "нарративный штраф (remove_item / update_world_fact)",
                }
                return data, {"kind": "death", "actor": enemy["name"], "hp": character.hp, "max_hp": character.max_hp}
            data = {
                "actor": enemy["name"],
                "kept": kept,
                "modifier": enemy["attack"],
                "total": kept + enemy["attack"],
                "ac": defense,
                "hit": hit,
                "damage": damage,
                "hp": character.hp,
                "max_hp": character.max_hp,
            }
            return data, {"kind": "enemy_attack", **data}

        if name == "end_combat":
            combat = await _get_combat(session, campaign.id)
            if combat is None:
                return {"error": "нет активного боя"}, None
            await session.delete(combat)
            reason = str(args.get("reason", "")).strip()
            return {"ok": True, "reason": reason}, {"kind": "combat_end", "reason": reason}

        if name == "award_xp":
            amount = int(args.get("amount", 0))
            if not 1 <= amount <= 1000:
                return {"error": "amount: от 1 до 1000"}, None
            data = award_xp(character, amount) | {"reason": args.get("reason", "")}
            return data, {"kind": "xp", **data}

        if name == "update_world_fact":
            key = str(args.get("key", "")).strip()[:64]
            fact = str(args.get("fact", "")).strip()[:500]
            if not key or not fact:
                return {"error": "нужны key и fact"}, None
            existing = (
                await session.execute(
                    select(WorldFact).where(WorldFact.campaign_id == campaign.id, WorldFact.key == key)
                )
            ).scalar_one_or_none()
            if existing is None:
                session.add(WorldFact(campaign_id=campaign.id, key=key, fact=fact))
            else:
                existing.fact = fact
            return {"ok": True, "key": key, "fact": fact}, {"kind": "fact", "key": key, "fact": fact}

        return {"error": f"неизвестный инструмент: {name}"}, None
    except (DiceError, ValueError, TypeError) as exc:
        return {"error": str(exc)}, None


def cards_summary(cards: list[dict]) -> str:
    """Compact one-line mechanics recap of a turn, fed back into the prompt history."""
    parts = []
    for card in cards:
        kind = card["kind"]
        if kind == "check":
            outcome = (
                "крит!"
                if card["critical"]
                else ("провал!" if card["fumble"] else ("успех" if card["success"] else "неудача"))
            )
            parts.append(
                f"проверка {card['ability_name']}: d20={card['kept']}{card['modifier']:+d}={card['total']} vs DC {card['dc']} — {outcome}"
            )
        elif kind == "damage":
            parts.append(f"бросок {card['notation']} = {card['total']}")
        elif kind == "hp":
            parts.append(f"HP {card['delta']:+d} → {card['hp']}/{card['max_hp']}")
        elif kind == "item":
            parts.append(f"предмет {'+' if card['action'] == 'add' else '−'}{card['item']}")
        elif kind == "fact":
            parts.append(f"журнал: {card['key']}")
        elif kind == "combat_start":
            parts.append("бой начался: " + ", ".join(f"{e['name']} ({e['hp']} HP)" for e in card["enemies"]))
        elif kind == "attack":
            outcome = (
                "крит!"
                if card["critical"]
                else ("провал!" if card["fumble"] else ("попадание" if card["hit"] else "промах"))
            )
            line = (
                f"атака {card['target']}: d20={card['kept']}{card['modifier']:+d}={card['total']} "
                f"vs КД {card['ac']} — {outcome}"
            )
            if card["damage"] is not None:
                line += f", урон {card['damage']} → {card['target_hp']}/{card['target_max_hp']}"
            if card["defeated"]:
                line += " — повержен"
            parts.append(line)
        elif kind == "enemy_attack":
            line = (
                f"{card['actor']} атакует: d20={card['kept']}{card['modifier']:+d}={card['total']} "
                f"vs защита {card['ac']} — {'попадание' if card['hit'] else 'промах'}"
            )
            if card["damage"] is not None:
                line += f", урон {card['damage']}"
            parts.append(line + f" → HP {card['hp']}/{card['max_hp']}")
        elif kind == "combat_end":
            parts.append("бой окончен")
        elif kind == "death":
            parts.append("игрок пал — откат к началу боя")
        elif kind == "xp":
            parts.append(f"+{card['amount']} XP → уровень {card['level']} ({card['xp']}/{card['xp_to_next']})")
    return "; ".join(parts)


_MARKER_RE = re.compile(r"\n*\[механика:[^\]]*\]|\*+call_tool\*+|call_tool")
_MARKER_STARTS = ("[механика:", "*call_tool", "call_tool")


def strip_mechanics(text: str) -> str:
    """Remove internal markers the model leaks into prose: [механика: …] and pseudo tool calls (*call_tool*)."""
    return _MARKER_RE.sub("", text).strip()


class StreamSanitizer:
    """Фильтрует служебные маркеры из стрима: незавершённый кусок маркера придерживается до следующего чанка."""

    def __init__(self) -> None:
        self._buf = ""

    def feed(self, text: str) -> str:
        self._buf = _MARKER_RE.sub("", self._buf + text)
        cut = len(self._buf)
        for start in _MARKER_STARTS:
            i = self._buf.find(start)
            if i != -1:
                cut = min(cut, i)
            for k in range(1, len(start)):
                if self._buf.endswith(start[:k]):
                    cut = min(cut, len(self._buf) - k)
        emit, self._buf = self._buf[:cut], self._buf[cut:]
        return emit

    def flush(self) -> str:
        buf, self._buf = self._buf, ""
        for start in _MARKER_STARTS:
            i = buf.find(start)
            if i != -1:
                buf = buf[:i]
        return _MARKER_RE.sub("", buf)


def tool_call_message(calls: list[dict], text: str) -> dict:
    """Build the assistant message with tool_calls for the next LLM round."""
    return {
        "role": "assistant",
        "content": text or None,
        "tool_calls": [
            {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}}
            for c in calls
        ],
    }


def tool_result_message(call_id: str, result: dict) -> dict:
    """Build the tool-role message carrying an execution result."""
    return {"role": "tool", "tool_call_id": call_id, "content": json.dumps(result, ensure_ascii=False)}

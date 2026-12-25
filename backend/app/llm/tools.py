"""Narrator tools: schemas for the LLM and code-side execution.

All dice and arithmetic happen here, never in the model: the LLM only
chooses which check to call and with what DC, then narrates the result.
"""

import json
import re
from dataclasses import asdict

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Campaign, Character, WorldFact
from app.game.dice import DiceError, roll_check, roll_dice
from app.game.rules import ABILITIES, ability_modifier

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

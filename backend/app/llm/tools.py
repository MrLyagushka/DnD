"""Narrator tools: schemas for the LLM and code-side execution.

All dice and arithmetic happen here, never in the model: the LLM only
chooses which check to call and with what DC, then narrates the result.
"""

import json
import re
from dataclasses import asdict

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Campaign, Character, Character5e, Combat, WorldFact
from app.game.combat import award_xp, player_defense, restore_character, snapshot_character, validate_enemies
from app.game.dice import DiceError, roll_check, roll_dice
from app.game.rules import ABILITIES, DC_SHIFT, ability_modifier
from app.game.rules5e import (
    CLASSES,
    SKILLS,
    SPELLS,
    award_xp_5e,
    champion_crit_min,
    proficiency_bonus,
    save_modifier,
    skill_modifier,
)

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


FIVEE_EXTRA_TOOLS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "skill_check",
            "description": "Проверка навыка 5e: d20 + модификатор характеристики + бонус мастерства (если есть владение) против DC. Вызови, когда исход действия игрока неочевиден. Числа бросает код.",
            "parameters": {
                "type": "object",
                "properties": {
                    "skill": {"type": "string", "enum": list(SKILLS), "description": "Ключ навыка из 5e-листа"},
                    "dc": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 30,
                        "description": "10 легко, 15 средне, 20 трудно",
                    },
                    "advantage": {"type": "boolean"},
                    "disadvantage": {"type": "boolean"},
                    "reason": {"type": "string", "description": "Что проверяем, кратко"},
                },
                "required": ["skill", "dc"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "saving_throw",
            "description": "Спасбросок 5e: d20 + модификатор + мастерство (если есть владение) против DC. Для ядов, ловушек, заклинаний и эффектов.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ability": {"type": "string", "enum": list(ABILITIES)},
                    "dc": {"type": "integer", "minimum": 1, "maximum": 30},
                    "advantage": {"type": "boolean"},
                    "disadvantage": {"type": "boolean"},
                    "reason": {"type": "string"},
                },
                "required": ["ability", "dc"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cast_spell",
            "description": "Сотворить заклинание: код тратит ячейку нужного уровня (level 0 = фокус, бесплатно). Если ячеек нет — вернётся ошибка, опиши иссякшую магию. Название заклинания — из мира/книги игрока.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "maxLength": 60, "description": "Название заклинания"},
                    "level": {
                        "type": "integer",
                        "minimum": 0,
                        "maximum": 9,
                        "description": "Уровень ячейки (0 = фокус)",
                    },
                },
                "required": ["name", "level"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "short_rest",
            "description": "Короткий отдых: игрок тратит кости хитов и лечится (бросает код). Вызывай, когда игрок отдыхает час и хочет залечить раны.",
            "parameters": {
                "type": "object",
                "properties": {
                    "hit_dice": {
                        "type": "integer",
                        "minimum": 0,
                        "maximum": 20,
                        "description": "Сколько костей хитов потратить",
                    },
                },
                "required": ["hit_dice"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "long_rest",
            "description": "Длинный отдых (8 часов): код восстанавливает все HP, половину костей хитов и все ячейки заклинаний.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]

_BY_NAME = {t["function"]["name"]: t for t in TOOLS}
_SHARED_NAMES = (
    "roll_damage",
    "apply_damage",
    "heal",
    "add_item",
    "remove_item",
    "start_combat",
    "enemy_attack",
    "end_combat",
    "update_world_fact",
)
_PLAYER_ATTACK_5E = {
    "type": "function",
    "function": {
        "name": "player_attack",
        "description": "Атака игрока в бою по 5e: код бросает d20 + модификатор + бонус мастерства против AC врага и урон. Крит 20 удваивает урон (воин-чемпион: 19–20 с 3 уровня, 18–20 с 15 — код учитывает).",
        "parameters": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Имя врага из списка боя"},
                "ability": {
                    "type": "string",
                    "enum": list(ABILITIES),
                    "description": "Чем атакует: сила/ловкость (оружие), интеллект/мудрость/харизма (магия)",
                },
                "damage": {"type": "string", "description": "Нотация урона, например 1d8+3"},
                "advantage": {"type": "boolean"},
                "disadvantage": {"type": "boolean"},
            },
            "required": ["target", "damage"],
        },
    },
}
_AWARD_XP_5E = {
    "type": "function",
    "function": {
        "name": "award_xp",
        "description": "Наградить игрока опытом (5e): уровень, HP и ячейки считает код по таблице 5e. За врага 25–50 XP по опасности, за квест 50–150.",
        "parameters": {
            "type": "object",
            "properties": {
                "amount": {"type": "integer", "minimum": 1, "maximum": 1000},
                "reason": {"type": "string", "description": "За что награда, кратко"},
            },
            "required": ["amount"],
        },
    },
}
FIVEE_TOOLS: list[dict] = [
    *FIVEE_EXTRA_TOOLS,
    _PLAYER_ATTACK_5E,
    _AWARD_XP_5E,
    *[_BY_NAME[n] for n in _SHARED_NAMES],
]


def tools_for(system: str) -> list[dict]:
    return FIVEE_TOOLS if system == "5e" else TOOLS


async def _get_combat(session: AsyncSession, campaign_id: int) -> Combat | None:
    return (await session.execute(select(Combat).where(Combat.campaign_id == campaign_id))).scalar_one_or_none()


async def _get_5e(session: AsyncSession, character_id: int) -> Character5e | None:
    return (
        await session.execute(select(Character5e).where(Character5e.character_id == character_id))
    ).scalar_one_or_none()


async def execute_tool(
    name: str, args: dict, character: Character, campaign: Campaign, session: AsyncSession
) -> tuple[dict, dict | None]:
    """Execute a narrator tool; return (result for the LLM, card for the UI).

    Mutations are flushed by the caller's commit at the end of the turn.
    Unknown tools and bad arguments return {"error": ...} so the model can react.
    """
    try:
        if name == "roll_check":
            if campaign.system == "5e":
                return {"error": "в 5e используй skill_check или saving_throw"}, None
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
            allowed = list(ABILITIES) if campaign.system == "5e" else ("strength", "dexterity", "intelligence")
            if ability not in allowed:
                return {"error": f"неизвестная характеристика атаки: {ability}"}, None
            modifier = ability_modifier(character.stats[ability])
            difficulty = character.difficulty
            crit_min = 20
            if campaign.system == "5e":
                modifier += proficiency_bonus(character.level)
                difficulty = "normal"
                row = await _get_5e(session, character.id)
                if row is not None:
                    crit_min = champion_crit_min(character.archetype, row.state.get("subclass", ""), character.level)
            check = roll_check(
                ability=ability,
                modifier=modifier,
                dc=enemy["ac"],
                difficulty=difficulty,
                advantage=bool(args.get("advantage", False)),
                disadvantage=bool(args.get("disadvantage", False)),
                crit_min=crit_min,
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
            shift = 0 if campaign.system == "5e" else DC_SHIFT[character.difficulty]
            defense = player_defense(character) - shift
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
            if campaign.system == "5e":
                row = await _get_5e(session, character.id)
                if row is None:
                    return {"error": "нет 5e-листа персонажа"}, None
                # копия: award_xp_5e мутирует state in-place, а SQLAlchemy не видит
                # смену значения, если мутировал сам атрибут — UPDATE не будет
                state = {**row.state}
                data = award_xp_5e(character, state, amount) | {"reason": args.get("reason", "")}
                row.state = state
            else:
                data = award_xp(character, amount) | {"reason": args.get("reason", "")}
            return data, {"kind": "xp", **data}

        if name in ("skill_check", "saving_throw"):
            if campaign.system != "5e":
                return {"error": f"{name} только для игр 5e"}, None
            row = await _get_5e(session, character.id)
            if row is None:
                return {"error": "нет 5e-листа персонажа"}, None
            if name == "skill_check":
                skill = args.get("skill", "")
                if skill not in SKILLS:
                    return {"error": f"неизвестный навык: {skill}"}, None
                ability = SKILLS[skill][1]
                modifier = skill_modifier(character.stats, row.state, skill, character.level)
                extra = {
                    "skill": skill,
                    "skill_name": SKILLS[skill][0],
                    "proficient": skill in row.state["skills"],
                }
                kind = "skill_check"
            else:
                ability = args.get("ability", "")
                if ability not in ABILITIES:
                    return {"error": f"неизвестная характеристика: {ability}"}, None
                modifier = save_modifier(character.stats, row.state, ability, character.level)
                extra = {"proficient": ability in row.state["saves"]}
                kind = "save"
            result = roll_check(
                ability=ability,
                modifier=modifier,
                dc=int(args.get("dc", 10)),
                difficulty="normal",
                advantage=bool(args.get("advantage", False)),
                disadvantage=bool(args.get("disadvantage", False)),
            )
            data = asdict(result) | {"ability_name": ABILITIES[ability], "reason": args.get("reason", "")} | extra
            return data, {"kind": kind, **data}

        if name == "cast_spell":
            if campaign.system != "5e":
                return {"error": "cast_spell только для игр 5e"}, None
            row = await _get_5e(session, character.id)
            if row is None:
                return {"error": "нет 5e-листа персонажа"}, None
            spell = str(args.get("name", "")).strip()[:60]
            level = int(args.get("level", 0))
            if not spell or not 0 <= level <= 9:
                return {"error": "нужны name и level 0–9"}, None
            known = row.state.get("spells")
            if known is not None:
                names = {SPELLS[key][0].casefold(): key for key in known if key in SPELLS}
                key = names.get(spell.casefold())
                if key is None:
                    available = ", ".join(SPELLS[k][0] for k in known if k in SPELLS)
                    return {"error": f"заклинание «{spell}» не выучено; доступно: {available}"}, None
                true_level = SPELLS[key][1]
                if level < true_level or (true_level == 0 and level != 0):
                    return {
                        "error": f"«{spell}» — круг {true_level}, укажи level {true_level} (или выше для ячейки)"
                    }, None
            if level == 0:
                data = {"name": spell, "level": 0, "cantrip": True}
                return data, {"kind": "spell", **data}
            slot = row.state["slots"].get(str(level))
            if slot is None or slot["used"] >= slot["max"]:
                return {"error": f"нет свободных ячеек уровня {level} — нужен отдых или фокус"}, None
            slots = {**row.state["slots"], str(level): {**slot, "used": slot["used"] + 1}}
            row.state = {**row.state, "slots": slots}
            data = {"name": spell, "level": level, "cantrip": False, "slots_left": slot["max"] - slot["used"] - 1}
            return data, {"kind": "spell", **data}

        if name in ("short_rest", "long_rest"):
            if campaign.system != "5e":
                return {"error": f"{name} только для игр 5e"}, None
            row = await _get_5e(session, character.id)
            if row is None:
                return {"error": "нет 5e-листа персонажа"}, None
            hd = row.state["hit_dice"]
            if name == "short_rest":
                available = character.level - hd["spent"]
                n = int(args.get("hit_dice", 0))
                if not 0 <= n <= available:
                    return {"error": f"доступно костей хитов: {available}"}, None
                con = ability_modifier(character.stats["constitution"])
                healed = sum(max(1, roll_dice(f"1d{hd['die']}").total + con) for _ in range(n))
                character.hp = min(character.max_hp, character.hp + healed)
                new_state = {**row.state, "hit_dice": {**hd, "spent": hd["spent"] + n}}
                casting = CLASSES[character.archetype]["casting"]
                if casting and casting["table"] == "pact":
                    new_state["slots"] = {k: {**v, "used": 0} for k, v in row.state["slots"].items()}
                row.state = new_state
                data = {
                    "rest": "short",
                    "healed": healed,
                    "hit_dice_left": available - n,
                    "hp": character.hp,
                    "max_hp": character.max_hp,
                }
            else:
                character.hp = character.max_hp
                recovered = (character.level + 1) // 2
                spent = max(0, hd["spent"] - recovered)
                slots = {k: {**v, "used": 0} for k, v in row.state["slots"].items()}
                row.state = {**row.state, "hit_dice": {**hd, "spent": spent}, "slots": slots}
                data = {
                    "rest": "long",
                    "hp": character.hp,
                    "max_hp": character.max_hp,
                    "hit_dice_left": character.level - spent,
                }
            return data, {"kind": "rest", **data}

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
        elif kind in ("skill_check", "save"):
            outcome = (
                "крит!"
                if card["critical"]
                else ("провал!" if card["fumble"] else ("успех" if card["success"] else "неудача"))
            )
            label = card["skill_name"] if kind == "skill_check" else f"спасбросок {card['ability_name']}"
            parts.append(
                f"{label}: d20={card['kept']}{card['modifier']:+d}={card['total']} vs DC {card['dc']} — {outcome}"
            )
        elif kind == "spell":
            suffix = " (фокус)" if card["cantrip"] else f" (ячейка {card['level']}, осталось {card['slots_left']})"
            parts.append(f"заклинание {card['name']}{suffix}")
        elif kind == "rest":
            if card["rest"] == "short":
                parts.append(f"короткий отдых: +{card['healed']} HP, костей хитов {card['hit_dice_left']}")
            else:
                parts.append("длинный отдых: HP и ячейки восстановлены")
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

"""Narrator tools: schemas for the LLM and code-side execution.

All dice and arithmetic happen here, never in the model: the LLM only
chooses which check to call and with what DC, then narrates the result.
"""

import json
from dataclasses import asdict

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Campaign, Character, Character5e, Combat, WorldFact
from app.game import npcs, quests, srd
from app.game.combat import (
    armor_class,
    award_xp,
    player_defense,
    roll_attack_damage,
    roll_strike_damage,
    snapshot_character,
    validate_enemies,
)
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
from app.llm.guards import find_item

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
                                "monster": {
                                    "type": "string",
                                    "description": "Название из бестиария SRD (Гоблин, Волк…): "
                                    "HP, КД и атаки код возьмёт из статблока",
                                },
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
                            "required": [],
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
                    "status": {
                        "type": "string",
                        "enum": list(quests.STATUSES),
                        "description": "Только для целей и квестов: active — получена, progress — есть "
                        "продвижение, done — выполнена",
                    },
                },
                "required": ["key", "fact"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_npc",
            "description": "Лист NPC: завести или изменить. Вызывай, когда появляется новый именованный NPC, "
            "меняется его отношение, здоровье или вещи. Числа статблока ставит код.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "maxLength": 40},
                    "template": {
                        "type": "string",
                        "description": "Статблок: Обыватель, Стражник, Бандит, Маг, Дворянин, Гоблин…",
                    },
                    "role": {"type": "string", "description": "Кто это"},
                    "attitude": {"type": "string", "description": "Отношение к героям"},
                    "notes": {"type": "string", "description": "Тайные заметки мастера"},
                    "hp_delta": {"type": "integer", "description": "Урон (минус) или лечение вне боя"},
                    "add_item": {"type": "string"},
                    "remove_item": {"type": "string"},
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gm_override",
            "description": "Исправить ошибку игры по просьбе игрока (несправедливая смерть, неверный урон, "
            "зависший бой). Сначала сверься с журналом механики: меняй только то, что действительно было "
            "ошибкой. Это не чит: желания игрока получить больше — не повод.",
            "parameters": {
                "type": "object",
                "properties": {
                    "reason": {"type": "string", "description": "Что пошло не так"},
                    "hp": {"type": "integer", "minimum": 1, "description": "Правильное HP героя"},
                    "enemy": {"type": "string"},
                    "enemy_hp": {"type": "integer", "minimum": 0},
                    "end_combat": {"type": "boolean"},
                },
                "required": ["reason"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lookup_monster",
            "description": "Статблок монстра из бестиария SRD: HP, КД, атаки, особенности, XP. Вызови, "
            "когда монстр появляется в сцене и нужны его способности. Для боя можно сразу "
            "start_combat с полем monster.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string", "description": "Название монстра"}},
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "roll_loot",
            "description": "Бросить добычу по таблице и сразу положить её в инвентарь. Только когда игрок "
            "обыскал тело, логово или вскрыл сокровищницу; один раз на каждое место. Не выдумывай "
            "монеты и магические предметы сам.",
            "parameters": {
                "type": "object",
                "properties": {
                    "kind": {
                        "type": "string",
                        "enum": list(srd.LOOT_KINDS),
                        "description": "pocket — карманы врага, lair — тайник или логово, "
                        "hoard — сокровищница в конце приключения",
                    },
                    "cr": {"type": "number", "minimum": 0, "maximum": 20, "description": "CR врага или места"},
                },
                "required": ["kind", "cr"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "spend_coins",
            "description": "Списать монеты игрока (покупка, взятка, плата). remove_item для монет не используй.",
            "parameters": {
                "type": "object",
                "properties": {
                    "gp": {"type": "integer", "minimum": 0},
                    "sp": {"type": "integer", "minimum": 0},
                    "cp": {"type": "integer", "minimum": 0},
                    "reason": {"type": "string"},
                },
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
    "lookup_monster",
    "roll_loot",
    "spend_coins",
    "set_npc",
    "gm_override",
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
                found = find_item(item, character.inventory)
                if found is None:
                    have = ", ".join(character.inventory) or "пусто"
                    return {"error": f"предмета «{item}» нет или название неоднозначно; в инвентаре: {have}"}, None
                item = found
                inventory = list(character.inventory)
                inventory.remove(item)
                character.inventory = inventory
            data = {"item": item, "inventory": character.inventory}
            return data, {"kind": "item", "action": "add" if name == "add_item" else "remove", "item": item}

        if name == "start_combat":
            if await _get_combat(session, campaign.id) is not None:
                return {"error": "бой уже идёт"}, None
            enemies = validate_enemies(
                args.get("enemies"), character.name, await npcs.dead_names(session, campaign.id)
            )
            await npcs.join_fight(session, campaign.id, enemies)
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
            wanted = npcs.key_of(target_name)
            enemy = next((e for e in enemies if npcs.key_of(e["name"]) == wanted and e["hp"] > 0), None)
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
            notation = str(args.get("damage", "1d6"))
            # проверяем нотацию до d20: иначе ошибка даёт бесплатный переброс атаки
            roll_attack_damage(notation, False)
            check = roll_check(
                ability=ability,
                modifier=modifier,
                dc=enemy["ac"],
                difficulty=difficulty,
                advantage=bool(args.get("advantage", False)),
                disadvantage=bool(args.get("disadvantage", False)),
                crit_min=crit_min,
            )
            damage = None
            if check.success:
                damage = roll_attack_damage(notation, check.critical, roll_dice)
                enemy["hp"] = max(0, enemy["hp"] - damage)
            # JSON-колонка не отслеживает мутации вложенных dict — переприсваиваем state целиком.
            combat.state = {**combat.state, "enemies": enemies}
            await npcs.set_hp(session, campaign.id, enemy["name"], enemy["hp"])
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
                if xp := sum(e.get("xp", 0) for e in enemies):
                    data["hint"] += (
                        f"; по статблокам {xp} XP на всю партию (раздели поровну, за один вызов не больше 1000)"
                    )
            return data, card

        if name == "enemy_attack":
            combat = await _get_combat(session, campaign.id)
            if combat is None:
                return {"error": "нет активного боя"}, None
            enemy_name = str(args.get("enemy", "")).strip()
            enemy = next(
                (
                    e
                    for e in combat.state["enemies"]
                    if npcs.key_of(e["name"]) == npcs.key_of(enemy_name) and e["hp"] > 0
                ),
                None,
            )
            if enemy is None:
                return {"error": f"нет такого живого врага: {enemy_name}"}, None
            strikes = enemy.get("strikes") or [{"name": "", "bonus": enemy["attack"], "damage": enemy["damage"]}]
            turn = enemy.get("next", 0) % len(strikes)
            strike = strikes[turn]
            if len(strikes) > 1:
                enemies = [{**e, "next": turn + 1} if e["name"] == enemy["name"] else e for e in combat.state["enemies"]]
                combat.state = {**combat.state, "enemies": enemies}
            kept = roll_dice("1d20").total
            shift = 0 if campaign.system == "5e" else DC_SHIFT[character.difficulty]
            if campaign.system == "5e":
                row = await _get_5e(session, character.id)
                defense = armor_class(character, row.state.get("subclass", "") if row else "")
            else:
                defense = player_defense(character) - shift
            hit = kept == 20 or (kept != 1 and kept + strike["bonus"] >= defense)
            damage = None
            if hit:
                damage = (
                    roll_strike_damage(strike, roll_dice)
                    if kept != 20
                    else sum(
                        roll_attack_damage(d, True, roll_dice) if not d.startswith("=") else int(d[1:])
                        for d in (strike["damage"], *strike.get("extra", []))
                    )
                )
                character.hp = max(0, character.hp - damage)
            data = {
                "actor": enemy["name"],
                "kept": kept,
                "modifier": strike["bonus"],
                "total": kept + strike["bonus"],
                "attack_name": strike["name"],
                "ac": defense,
                "hit": hit,
                "damage": damage,
                "hp": character.hp,
                "max_hp": character.max_hp,
            }
            card = {"kind": "enemy_attack", **data}
            left = len(strikes) - turn - 1
            if left:
                data = data | {"hint": f"мультиатака: вызови enemy_attack для {enemy_name} ещё {left} раз"}
            return data, card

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
            if await _get_combat(session, campaign.id) is not None:
                return {"error": "отдыхать посреди боя нельзя"}, None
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
            data = {"key": key, "fact": fact}
            if quests.is_quest_key(key):
                data["status"] = await quests.save_quest(session, campaign.id, existing, key, fact, args.get("status"))
            elif existing is None:
                session.add(WorldFact(campaign_id=campaign.id, key=key, fact=fact))
            else:
                existing.fact = fact
            return {"ok": True, **data}, {"kind": "fact", **data}

        if name == "set_npc":
            data = await npcs.update(session, campaign.id, args)
            return data, None

        if name == "gm_override":
            reason = str(args.get("reason", "")).strip()[:200]
            if not reason:
                return {"error": "нужна причина исправления"}, None
            changes = []
            combat = await _get_combat(session, campaign.id)
            if args.get("hp") is not None:
                character.hp = max(1, min(character.max_hp, int(args["hp"])))
                changes.append(f"{character.name}: HP {character.hp}/{character.max_hp}")
                if combat is not None and character.name in combat.state.get("out", []):
                    combat.state = {**combat.state, "out": [n for n in combat.state["out"] if n != character.name]}
            if args.get("enemy") and args.get("enemy_hp") is not None and combat is not None:
                wanted = npcs.key_of(str(args["enemy"]))
                enemies = [dict(e) for e in combat.state["enemies"]]
                enemy = next((e for e in enemies if npcs.key_of(e["name"]) == wanted), None)
                if enemy is None:
                    return {"error": f"нет такого врага: {args['enemy']}"}, None
                enemy["hp"] = max(0, min(enemy["max_hp"], int(args["enemy_hp"])))
                combat.state = {**combat.state, "enemies": enemies}
                await npcs.set_hp(session, campaign.id, enemy["name"], enemy["hp"])
                changes.append(f"{enemy['name']}: HP {enemy['hp']}/{enemy['max_hp']}")
                if all(e["hp"] <= 0 for e in enemies):
                    args = args | {"end_combat": True}
            if args.get("end_combat") and combat is not None:
                await session.delete(combat)
                changes.append("бой прекращён")
            if not changes:
                return {"error": "нечего менять: укажи hp, enemy+enemy_hp или end_combat"}, None
            data = {"reason": reason, "changes": "; ".join(changes)}
            return data, {"kind": "gm_fix", **data}

        if name == "lookup_monster":
            query = str(args.get("name", "")).strip()
            key = srd.find_monster(query)
            if key is None:
                return {"error": f"нет в бестиарии: {query}", "similar": srd.suggest_monsters(query)}, None
            # без карточки: статблок видит только мастер
            return srd.statblock(key) | {"safe_cr_for_one_hero": srd.safe_cr(character.level)}, None

        if name == "roll_loot":
            loot = srd.roll_loot(str(args.get("kind", "")), float(args.get("cr", 0)), character.level)
            names = [item["name"] for item in loot["items"]]
            character.inventory = [*srd.add_coins(character.inventory, loot["coins"]), *names]
            card = {"kind": "loot", "coins": srd.format_coins(loot["coins"]), "items": names}
            return {**card, "items": loot["items"], "note": "уже в инвентаре, add_item не нужен"}, card

        if name == "spend_coins":
            coins = {c: max(0, int(args.get(c, 0))) for c in ("gp", "sp", "cp")}
            character.inventory = srd.spend_coins(character.inventory, coins)
            data = {"coins": srd.format_coins(coins), "reason": args.get("reason", "")}
            return data | {"inventory": character.inventory}, {"kind": "spend", **data}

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
        elif kind == "loot":
            parts.append("добыча: " + ", ".join(filter(None, [card["coins"], *card["items"]])))
        elif kind == "spend":
            parts.append(f"потрачено {card['coins']}")
        elif kind == "gm_fix":
            parts.append(f"мастер исправил ошибку: {card['changes']}")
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

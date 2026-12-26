"""Combat helpers: enemy validation, initiative math, XP curve and death rollback."""

import re

from app.game import srd
from app.game.dice import DiceError, roll_dice
from app.game.rules import ability_modifier

MAX_ENEMIES = 6
LEVEL_HP_BONUS = 3


def xp_to_next(level: int) -> int:
    """XP needed to advance from the current level to the next one."""
    return level * 100


def player_defense(character) -> int:
    """Target number for enemy attacks: 10 + modifier of Dexterity."""
    return 10 + ability_modifier(character.stats["dexterity"])


def validate_enemies(raw, player_name: str, dead: frozenset[str] | set[str] = frozenset()) -> list[dict]:
    """Normalize the LLM-provided enemy list; raise ValueError on bad input."""
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_ENEMIES:
        raise ValueError(f"врагов: от 1 до {MAX_ENEMIES}")
    enemies: list[dict] = []
    names: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("враг должен быть объектом")
        name = str(item.get("name") or "").strip()[:40]
        block = None
        if item.get("monster"):
            key = srd.find_monster(item["monster"])
            if key is None:
                near = ", ".join(srd.suggest_monsters(item["monster"])) or "похожих нет"
                raise ValueError(f"нет в бестиарии: {item['monster']} (похожие: {near})")
            block = srd.statblock(key)
            name = name or block["name"]
            base, number = name, 2
            while name in names or name.casefold().replace("ё", "е") in dead:
                name, number = f"{base} {number}", number + 1
            # статблок главнее чисел модели: монстра нельзя ни ослабить, ни усилить
            first = block["strikes"][0]
            item = {"hp": block["hp"], "ac": block["ac"], "attack": first["bonus"], "damage": first["damage"]}
        if not name or name in names or name == player_name:
            raise ValueError(f"пустое, повторяющееся или совпадающее с именем игрока имя врага: {name!r}")
        if name.casefold().replace("ё", "е") in dead:
            raise ValueError(f"{name} уже мёртв и не может драться")
        names.add(name)
        hp = int(item.get("hp", 5))
        if not 1 <= hp <= 200:
            raise ValueError(f"hp врага {name}: от 1 до 200")
        ac = int(item.get("ac", 12))
        if not 6 <= ac <= 25:
            raise ValueError(f"ac врага {name}: от 6 до 25")
        attack = int(item.get("attack", 2))
        if not 0 <= attack <= 10:
            raise ValueError(f"бонус атаки врага {name}: от 0 до 10")
        damage = str(item.get("damage", "1d4")).strip()[:20]
        try:
            roll_dice(damage)
        except DiceError as exc:
            raise ValueError(f"урон врага {name}: {exc}") from exc
        enemy = {"name": name, "hp": hp, "max_hp": hp, "ac": ac, "attack": attack, "damage": damage}
        if block:
            enemy |= {"monster": block["monster"], "xp": block["xp"], "strikes": block["strikes"], "next": 0}
        enemies.append(enemy)
    return enemies


def roll_strike_damage(strike: dict, roll=roll_dice) -> int:
    """Урон одного удара: основные кости + дополнительные; «=N» — фиксированный урон."""
    return sum(
        int(dice[1:]) if dice.startswith("=") else roll(dice).total
        for dice in (strike["damage"], *strike.get("extra", []))
    )


_SINGLE = re.compile(r"^\d*d\d+([+-]\d+)?$", re.IGNORECASE)


def roll_attack_damage(notation: str, critical: bool, roll=roll_dice) -> int:
    """Урон атаки: «1d8+3+1d6» тоже годится; крит удваивает только кости, не модификатор."""
    text = notation.replace(" ", "")
    if _SINGLE.match(text):
        dice, flat = [text], 0
    else:
        parts = text.split("+")
        dice = [p for p in parts if "d" in p.lower()]
        flat = sum(int(p) for p in parts if "d" not in p.lower())
    if not dice:
        raise DiceError(f"неверная нотация кубиков: {notation!r}")
    total = flat + sum(roll(d).total for d in dice)
    if critical:
        total += sum(r.total - r.modifier for r in (roll(d) for d in dice))
    return max(0, total)


def armor_class(character, subclass: str = "") -> int:
    """КД героя 5e по доспехам из инвентаря и умениям класса."""
    dex = ability_modifier(character.stats["dexterity"])
    items = [i.casefold().replace("ё", "е") for i in character.inventory]

    def has(*words: str) -> bool:
        return any(all(w in item for w in words) for item in items)

    options = [10 + dex]
    if has("латы") or has("латный"):
        options.append(18)
    if has("кольчужн", "рубах"):
        options.append(13 + min(dex, 2))
    elif has("кольчуг"):
        options.append(16)
    if has("чешуйчат"):
        options.append(14 + min(dex, 2))
    if has("шкур"):
        options.append(12 + min(dex, 2))
    if has("кожан", "доспех"):
        options.append(11 + dex)
    if character.archetype == "barbarian":
        options.append(10 + dex + ability_modifier(character.stats["constitution"]))
    if subclass == "draconic":
        options.append(13 + dex)
    shield = 2 if any(item.startswith("щит") for item in items) else 0
    best = max(options) + shield
    if character.archetype == "monk" and not shield:
        best = max(best, 10 + dex + ability_modifier(character.stats["wisdom"]))
    return best


def snapshot_character(character) -> dict:
    """Character fields captured at combat start, restored on death."""
    return {
        "hp": character.hp,
        "max_hp": character.max_hp,
        "level": character.level,
        "xp": character.xp,
        "stats": dict(character.stats),
        "abilities": list(character.abilities),
        "inventory": list(character.inventory),
    }


def restore_character(character, snapshot: dict) -> None:
    """Roll the character back to the combat-start snapshot after death."""
    character.hp = snapshot["hp"]
    character.max_hp = snapshot["max_hp"]
    character.level = snapshot["level"]
    character.xp = snapshot["xp"]
    character.stats = dict(snapshot["stats"])
    character.abilities = list(snapshot["abilities"])
    character.inventory = list(snapshot["inventory"])


def award_xp(character, amount: int) -> dict:
    """Add XP and apply level-ups (threshold level*100, +3 max HP per level)."""
    character.xp += amount
    leveled_up = False
    while character.xp >= xp_to_next(character.level):
        character.xp -= xp_to_next(character.level)
        character.level += 1
        character.max_hp += LEVEL_HP_BONUS
        character.hp = min(character.max_hp, character.hp + LEVEL_HP_BONUS)
        leveled_up = True
    return {
        "amount": amount,
        "xp": character.xp,
        "level": character.level,
        "xp_to_next": xp_to_next(character.level),
        "leveled_up": leveled_up,
        "hp": character.hp,
        "max_hp": character.max_hp,
    }

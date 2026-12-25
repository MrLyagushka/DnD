"""Combat helpers: enemy validation, initiative math, XP curve and death rollback."""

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


def validate_enemies(raw, player_name: str) -> list[dict]:
    """Normalize the LLM-provided enemy list; raise ValueError on bad input."""
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_ENEMIES:
        raise ValueError(f"врагов: от 1 до {MAX_ENEMIES}")
    enemies: list[dict] = []
    names: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("враг должен быть объектом")
        name = str(item.get("name", "")).strip()[:40]
        if not name or name in names or name == player_name:
            raise ValueError(f"пустое, повторяющееся или совпадающее с именем игрока имя врага: {name!r}")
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
        enemies.append({"name": name, "hp": hp, "max_hp": hp, "ac": ac, "attack": attack, "damage": damage})
    return enemies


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

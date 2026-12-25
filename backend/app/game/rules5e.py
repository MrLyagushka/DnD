"""DnD 5e core rules: 18 SRD skills (русские названия как на вики dnd.su), классы, прокачка.

Всю арифметику считает код: бонус мастерства, пороги XP, ячейки заклинаний, кости хитов.
"""

from app.game.rules import ability_modifier

SKILLS: dict[str, tuple[str, str]] = {
    "athletics": ("Атлетика", "strength"),
    "acrobatics": ("Акробатика", "dexterity"),
    "sleight_of_hand": ("Ловкость рук", "dexterity"),
    "stealth": ("Скрытность", "dexterity"),
    "arcana": ("Магия", "intelligence"),
    "history": ("История", "intelligence"),
    "investigation": ("Расследование", "intelligence"),
    "nature": ("Природа", "intelligence"),
    "religion": ("Религия", "intelligence"),
    "animal_handling": ("Уход за животными", "wisdom"),
    "insight": ("Проницательность", "wisdom"),
    "medicine": ("Медицина", "wisdom"),
    "perception": ("Восприятие", "wisdom"),
    "survival": ("Выживание", "wisdom"),
    "deception": ("Обман", "charisma"),
    "intimidation": ("Запугивание", "charisma"),
    "performance": ("Выступление", "charisma"),
    "persuasion": ("Убеждение", "charisma"),
}

CLASSES: dict[str, dict] = {
    "warrior": {
        "name": "Воин",
        "hit_die": 10,
        "saves": ["strength", "constitution"],
        "skills": ["athletics", "intimidation"],
        "casting": None,
    },
    "rogue": {
        "name": "Плут",
        "hit_die": 8,
        "saves": ["dexterity", "intelligence"],
        "skills": ["stealth", "sleight_of_hand"],
        "casting": None,
    },
    "mage": {
        "name": "Волшебник",
        "hit_die": 6,
        "saves": ["intelligence", "wisdom"],
        "skills": ["arcana", "history"],
        "casting": {"ability": "intelligence", "table": "full"},
    },
    "ranger": {
        "name": "Следопыт",
        "hit_die": 10,
        "saves": ["strength", "dexterity"],
        "skills": ["survival", "perception"],
        "casting": {"ability": "wisdom", "table": "half"},
    },
}

# Кумулятивные пороги XP 5e (индекс = уровень - 1), потолок 20.
XP_THRESHOLDS = [
    0,
    300,
    900,
    2700,
    6500,
    14000,
    23000,
    34000,
    48000,
    64000,
    85000,
    100000,
    120000,
    140000,
    165000,
    195000,
    225000,
    265000,
    305000,
    355000,
]
ASI_LEVELS = (4, 8, 12, 16, 19)

# Ячейки заклинаний по уровням персонажа: список Counts для уровней заклинаний 1..9.
FULL_SLOTS = [
    [2],
    [3],
    [4, 2],
    [4, 3],
    [4, 3, 2],
    [4, 3, 3],
    [4, 3, 3, 1],
    [4, 3, 3, 2],
    [4, 3, 3, 3, 1],
    [4, 3, 3, 3, 2],
    [4, 3, 3, 3, 2, 1],
    [4, 3, 3, 3, 2, 1],
    [4, 3, 3, 3, 2, 1, 1],
    [4, 3, 3, 3, 2, 1, 1],
    [4, 3, 3, 3, 2, 1, 1, 1],
    [4, 3, 3, 3, 2, 1, 1, 1],
    [4, 3, 3, 3, 2, 1, 1, 1, 1],
    [4, 3, 3, 3, 3, 1, 1, 1, 1],
    [4, 3, 3, 3, 3, 2, 1, 1, 1],
    [4, 3, 3, 3, 3, 2, 2, 1, 1],
]
HALF_SLOTS = [
    [],
    [2],
    [3],
    [3],
    [4, 2],
    [4, 2],
    [4, 3],
    [4, 3],
    [4, 3, 2],
    [4, 3, 2],
    [4, 3, 3],
    [4, 3, 3],
    [4, 3, 3, 1],
    [4, 3, 3, 1],
    [4, 3, 3, 2],
    [4, 3, 3, 2],
    [4, 3, 3, 3, 1],
    [4, 3, 3, 3, 1],
    [4, 3, 3, 3, 2],
    [4, 3, 3, 3, 2],
]


def proficiency_bonus(level: int) -> int:
    return 2 + (level - 1) // 4


def level_for_xp(xp: int) -> int:
    level = 1
    for i, threshold in enumerate(XP_THRESHOLDS):
        if xp >= threshold:
            level = i + 1
    return level


def xp_to_next_5e(level: int, xp: int) -> int:
    if level >= 20:
        return 0
    return XP_THRESHOLDS[level] - xp


def spell_slots_max(archetype: str, level: int) -> dict[str, dict]:
    casting = CLASSES[archetype]["casting"]
    if casting is None:
        return {}
    table = FULL_SLOTS if casting["table"] == "full" else HALF_SLOTS
    counts = table[min(level, 20) - 1]
    return {str(i + 1): {"max": n, "used": 0} for i, n in enumerate(counts)}


def new_5e_state(archetype: str) -> dict:
    cls = CLASSES[archetype]
    return {
        "skills": list(cls["skills"]),
        "saves": list(cls["saves"]),
        "hit_dice": {"die": cls["hit_die"], "spent": 0},
        "slots": spell_slots_max(archetype, 1),
        "pending_asi": 0,
    }


def starting_hp_5e(archetype: str, stats: dict) -> int:
    return CLASSES[archetype]["hit_die"] + ability_modifier(stats["constitution"])


def skill_modifier(stats: dict, state: dict, skill: str, level: int) -> int:
    ability = SKILLS[skill][1]
    mod = ability_modifier(stats[ability])
    if skill in state["skills"]:
        mod += proficiency_bonus(level)
    return mod


def save_modifier(stats: dict, state: dict, ability: str, level: int) -> int:
    mod = ability_modifier(stats[ability])
    if ability in state["saves"]:
        mod += proficiency_bonus(level)
    return mod


def award_xp_5e(character, state: dict, amount: int) -> dict:
    """5e XP кумулятивный: уровень из таблицы, HP по кости хитов, ASI на 4/8/12/16/19."""
    character.xp += amount
    new_level = level_for_xp(character.xp)
    leveled_up = new_level > character.level
    cls = CLASSES[character.archetype]
    con_mod = ability_modifier(character.stats["constitution"])
    while character.level < new_level:
        character.level += 1
        gain = max(1, cls["hit_die"] // 2 + 1 + con_mod)
        character.max_hp += gain
        character.hp = min(character.max_hp, character.hp + gain)
        if character.level in ASI_LEVELS:
            state["pending_asi"] += 1
    for key, slot in spell_slots_max(character.archetype, character.level).items():
        current = state["slots"].get(key, {"max": 0, "used": 0})
        state["slots"][key] = {"max": slot["max"], "used": min(current["used"], slot["max"])}
    return {
        "amount": amount,
        "xp": character.xp,
        "level": character.level,
        "xp_to_next": xp_to_next_5e(character.level, character.xp),
        "leveled_up": leveled_up,
        "hp": character.hp,
        "max_hp": character.max_hp,
        "pending_asi": state["pending_asi"],
    }

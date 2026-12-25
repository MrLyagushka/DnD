"""DnD 5e core rules: 18 SRD skills (русские названия как на вики dnd.su), классы, прокачка.

Всю арифметику считает код: бонус мастерства, пороги XP, ячейки заклинаний, кости хитов.
"""

from app.game.rules import ABILITIES, ability_modifier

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

# Списки навыков класса — SRD; при создании игрок выбирает 2 из них.
CLASSES: dict[str, dict] = {
    "warrior": {
        "name": "Воин",
        "hit_die": 10,
        "saves": ["strength", "constitution"],
        "skills": [
            "acrobatics",
            "animal_handling",
            "athletics",
            "history",
            "insight",
            "intimidation",
            "perception",
            "survival",
        ],
        "casting": None,
    },
    "rogue": {
        "name": "Плут",
        "hit_die": 8,
        "saves": ["dexterity", "intelligence"],
        "skills": [
            "acrobatics",
            "athletics",
            "deception",
            "insight",
            "intimidation",
            "investigation",
            "perception",
            "performance",
            "persuasion",
            "sleight_of_hand",
            "stealth",
        ],
        "casting": None,
    },
    "mage": {
        "name": "Волшебник",
        "hit_die": 6,
        "saves": ["intelligence", "wisdom"],
        "skills": ["arcana", "history", "insight", "investigation", "medicine", "religion"],
        "casting": {"ability": "intelligence", "table": "full"},
    },
    "ranger": {
        "name": "Следопыт",
        "hit_die": 10,
        "saves": ["strength", "dexterity"],
        "skills": [
            "animal_handling",
            "athletics",
            "insight",
            "investigation",
            "nature",
            "perception",
            "stealth",
            "survival",
        ],
        "casting": {"ability": "wisdom", "table": "half"},
    },
}

# Стандартный массив 5e: игрок расставляет эти значения по характеристикам.
STANDARD_ARRAY = (15, 14, 13, 12, 10, 8)

RACES: dict[str, dict] = {
    "human": {
        "name": "Человек",
        "bonuses": dict.fromkeys(ABILITIES, 1),
        "description": "+1 ко всем характеристикам",
    },
    "elf": {"name": "Эльф", "bonuses": {"dexterity": 2}, "description": "+2 Ловкость"},
    "dwarf": {"name": "Дворф", "bonuses": {"constitution": 2}, "description": "+2 Телосложение"},
    "halfling": {"name": "Полурослик", "bonuses": {"dexterity": 2}, "description": "+2 Ловкость"},
    "half_orc": {
        "name": "Полуорк",
        "bonuses": {"strength": 2, "constitution": 1},
        "description": "+2 Сила, +1 Телосложение",
    },
    "tiefling": {
        "name": "Тифлинг",
        "bonuses": {"charisma": 2, "intelligence": 1},
        "description": "+2 Харизма, +1 Интеллект",
    },
}


def apply_race_bonuses(stats: dict, race: str) -> dict:
    """Расовые бонусы к характеристикам (потолок 20)."""
    bonuses = RACES[race]["bonuses"]
    return {key: min(20, value + bonuses.get(key, 0)) for key, value in stats.items()}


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


def new_5e_state(archetype: str, skills: list[str] | None = None, race: str = "") -> dict:
    """Состояние 5e-персонажа; без выбора навыков — первые 2 из списка класса."""
    cls = CLASSES[archetype]
    return {
        "skills": list(skills) if skills is not None else list(cls["skills"][:2]),
        "saves": list(cls["saves"]),
        "hit_dice": {"die": cls["hit_die"], "spent": 0},
        "slots": spell_slots_max(archetype, 1),
        "pending_asi": 0,
        "race": race,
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

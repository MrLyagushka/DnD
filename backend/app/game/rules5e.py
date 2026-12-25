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
    "barbarian": {
        "name": "Варвар",
        "hit_die": 12,
        "saves": ["strength", "constitution"],
        "skills": ["animal_handling", "athletics", "intimidation", "nature", "perception", "survival"],
        "casting": None,
    },
    "bard": {
        "name": "Бард",
        "hit_die": 8,
        "saves": ["dexterity", "charisma"],
        # SRD: бард выбирает любые навыки; в ядре — 2 из всех 18.
        "skills": list(SKILLS),
        "casting": {"ability": "charisma", "table": "full"},
    },
    "cleric": {
        "name": "Жрец",
        "hit_die": 8,
        "saves": ["wisdom", "charisma"],
        "skills": ["history", "insight", "medicine", "persuasion", "religion"],
        "casting": {"ability": "wisdom", "table": "full"},
    },
    "druid": {
        "name": "Друид",
        "hit_die": 8,
        "saves": ["intelligence", "wisdom"],
        "skills": [
            "arcana",
            "animal_handling",
            "insight",
            "medicine",
            "nature",
            "perception",
            "religion",
            "survival",
        ],
        "casting": {"ability": "wisdom", "table": "full"},
    },
    "monk": {
        "name": "Монах",
        "hit_die": 8,
        "saves": ["strength", "dexterity"],
        "skills": ["acrobatics", "athletics", "history", "insight", "religion", "stealth"],
        "casting": None,
    },
    "paladin": {
        "name": "Паладин",
        "hit_die": 10,
        "saves": ["wisdom", "charisma"],
        "skills": ["athletics", "insight", "intimidation", "medicine", "persuasion", "religion"],
        "casting": {"ability": "charisma", "table": "half"},
    },
    "sorcerer": {
        "name": "Чародей",
        "hit_die": 6,
        "saves": ["constitution", "charisma"],
        "skills": ["arcana", "deception", "insight", "intimidation", "persuasion", "religion"],
        "casting": {"ability": "charisma", "table": "full"},
    },
    "warlock": {
        "name": "Колдун",
        "hit_die": 8,
        "saves": ["wisdom", "charisma"],
        "skills": ["arcana", "deception", "history", "intimidation", "investigation", "nature", "religion"],
        "casting": {"ability": "charisma", "table": "pact"},
    },
}

# Покупка характеристик по SRD: бюджет 27 очков, значения 8–15 (до расовых бонусов).
POINT_BUY = {
    "budget": 27,
    "min": 8,
    "max": 15,
    "costs": {8: 0, 9: 1, 10: 2, 11: 3, 12: 4, 13: 5, 14: 7, 15: 9},
}


def point_buy_spent(stats: dict) -> int:
    return sum(POINT_BUY["costs"][value] for value in stats.values())


def valid_point_buy(stats: dict) -> bool:
    costs = POINT_BUY["costs"]
    return (
        set(stats) == set(ABILITIES)
        and all(value in costs for value in stats.values())
        and point_buy_spent(stats) <= POINT_BUY["budget"]
    )


# Заклинания SRD (курированный список ядра): ключ → (название, круг, классы).
# Фокусы — круг 0; при создании игрок выбирает из списка своего класса.
SPELLS: dict[str, tuple[str, int, tuple[str, ...]]] = {
    "fire_bolt": ("Огненный снаряд", 0, ("mage", "sorcerer")),
    "ray_of_frost": ("Луч холода", 0, ("mage", "sorcerer")),
    "mage_hand": ("Волшебная рука", 0, ("mage", "sorcerer", "bard", "warlock")),
    "prestidigitation": ("Фокусы", 0, ("mage", "sorcerer", "bard", "warlock")),
    "minor_illusion": ("Малая иллюзия", 0, ("mage", "sorcerer", "bard", "warlock")),
    "light": ("Свет", 0, ("mage", "cleric", "bard", "sorcerer")),
    "chill_touch": ("Леденящее прикосновение", 0, ("mage", "sorcerer", "warlock")),
    "blade_ward": ("Защита от оружия", 0, ("mage", "sorcerer", "bard", "warlock")),
    "friends": ("Дружба", 0, ("mage", "sorcerer", "bard", "warlock")),
    "dancing_lights": ("Пляшущие огоньки", 0, ("mage", "sorcerer", "bard")),
    "message": ("Сообщение", 0, ("mage", "sorcerer", "bard")),
    "mending": ("Починка", 0, ("mage", "sorcerer", "bard", "cleric", "druid")),
    "sacred_flame": ("Священное пламя", 0, ("cleric",)),
    "guidance": ("Указание", 0, ("cleric", "druid")),
    "thaumaturgy": ("Чудотворство", 0, ("cleric",)),
    "resistance": ("Сопротивление", 0, ("cleric", "druid")),
    "spare_the_dying": ("Уход за умирающим", 0, ("cleric",)),
    "druidcraft": ("Искусство друидов", 0, ("druid",)),
    "produce_flame": ("Сотворение пламени", 0, ("druid",)),
    "shillelagh": ("Дубинка", 0, ("druid",)),
    "poison_spray": ("Ядовитые брызги", 0, ("druid", "sorcerer", "warlock")),
    "vicious_mockery": ("Злая насмешка", 0, ("bard",)),
    "eldritch_blast": ("Мистический заряд", 0, ("warlock",)),
    "magic_missile": ("Волшебная стрела", 1, ("mage", "sorcerer")),
    "shield": ("Щит", 1, ("mage", "sorcerer")),
    "mage_armor": ("Доспехи мага", 1, ("mage", "sorcerer")),
    "sleep": ("Усыпление", 1, ("mage", "sorcerer", "bard")),
    "charm_person": ("Очарование личности", 1, ("mage", "sorcerer", "bard", "druid", "warlock")),
    "detect_magic": ("Обнаружение магии", 1, ("mage", "sorcerer", "bard", "cleric", "druid", "paladin", "ranger")),
    "burning_hands": ("Огненные ладони", 1, ("mage", "sorcerer", "cleric")),
    "thunderwave": ("Волна грома", 1, ("mage", "sorcerer", "bard", "druid")),
    "chromatic_orb": ("Хроматический шар", 1, ("mage", "sorcerer")),
    "witch_bolt": ("Ведьмин снаряд", 1, ("mage", "sorcerer", "warlock")),
    "expeditious_retreat": ("Поспешное отступление", 1, ("mage", "sorcerer", "warlock")),
    "feather_fall": ("Падение пёрышком", 1, ("mage", "sorcerer", "bard")),
    "disguise_self": ("Маскировка", 1, ("mage", "sorcerer", "bard")),
    "silent_image": ("Безмолвный образ", 1, ("mage", "sorcerer", "bard")),
    "find_familiar": ("Поиск фамильяра", 1, ("mage",)),
    "identify": ("Опознание", 1, ("mage", "bard")),
    "comprehend_languages": ("Понимание языков", 1, ("mage", "sorcerer", "bard", "warlock")),
    "fog_cloud": ("Туманное облако", 1, ("mage", "sorcerer", "druid", "ranger")),
    "cure_wounds": ("Лечение ран", 1, ("cleric", "druid", "bard", "paladin", "ranger")),
    "healing_word": ("Лечащее слово", 1, ("cleric", "druid", "bard")),
    "bless": ("Благословение", 1, ("cleric", "paladin")),
    "guiding_bolt": ("Направленный снаряд", 1, ("cleric",)),
    "inflict_wounds": ("Нанесение ран", 1, ("cleric",)),
    "sanctuary": ("Убежище", 1, ("cleric",)),
    "shield_of_faith": ("Щит веры", 1, ("cleric", "paladin")),
    "command": ("Приказ", 1, ("cleric", "paladin")),
    "protection_from_evil_and_good": ("Защита от зла и добра", 1, ("cleric", "paladin", "warlock")),
    "entangle": ("Опутывание", 1, ("druid", "ranger")),
    "faerie_fire": ("Огонь фей", 1, ("druid", "bard")),
    "goodberry": ("Доброягоды", 1, ("druid", "ranger")),
    "animal_friendship": ("Дружба с животными", 1, ("druid", "ranger", "bard")),
    "speak_with_animals": ("Разговор с животными", 1, ("druid", "ranger", "bard")),
    "jump": ("Прыжок", 1, ("mage", "sorcerer", "druid", "ranger")),
    "longstrider": ("Долгий шаг", 1, ("bard", "druid", "ranger")),
    "heroism": ("Героизм", 1, ("bard", "paladin")),
    "dissonant_whispers": ("Диссонирующий шёпот", 1, ("bard",)),
    "tashas_hideous_laughter": ("Жуткий смех Таши", 1, ("bard",)),
    "hex": ("Сглаз", 1, ("warlock",)),
    "armor_of_agathys": ("Доспех Агатиса", 1, ("warlock",)),
    "arms_of_hadar": ("Руки Хадара", 1, ("warlock",)),
    "hellish_rebuke": ("Адское возмездие", 1, ("warlock",)),
    "hunters_mark": ("Метка охотника", 1, ("ranger",)),
    "hail_of_thorns": ("Град шипов", 1, ("ranger",)),
    "ensnaring_strike": ("Опутывающий удар", 1, ("ranger",)),
    "searing_smite": ("Палящая кара", 1, ("paladin",)),
    "wrathful_smite": ("Гневная кара", 1, ("paladin",)),
    "thunderous_smite": ("Громовая кара", 1, ("paladin",)),
    "compelled_duel": ("Вынужденная дуэль", 1, ("paladin",)),
    "divine_favor": ("Божественное благоволение", 1, ("paladin",)),
}


def class_spells(archetype: str, level: int) -> list[str]:
    """Ключи заклинаний класса заданного круга в порядке списка SPELLS."""
    return [key for key, (_, lvl, classes) in SPELLS.items() if lvl == level and archetype in classes]


def spell_pick_counts(archetype: str) -> tuple[int, int]:
    """Сколько фокусов и заклинаний 1 круга выбирает класс при создании."""
    casting = CLASSES[archetype]["casting"]
    if casting is None:
        return 0, 0
    if casting["table"] == "half":
        return 0, 2
    return 2, 2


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


# Pact-магия колдуна: (круг ячейки, число ячеек) по уровням 1..20; восстановление на коротком отдыхе.
PACT_SLOTS = [
    (1, 1),
    (1, 2),
    (2, 2),
    (2, 2),
    (3, 2),
    (3, 2),
    (4, 2),
    (4, 2),
    (5, 2),
    (5, 2),
    (5, 3),
    (5, 3),
    (5, 3),
    (5, 3),
    (5, 3),
    (5, 3),
    (5, 4),
    (5, 4),
    (5, 4),
    (5, 4),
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
    if casting["table"] == "pact":
        slot_level, count = PACT_SLOTS[min(level, 20) - 1]
        return {str(slot_level): {"max": count, "used": 0}}
    table = FULL_SLOTS if casting["table"] == "full" else HALF_SLOTS
    counts = table[min(level, 20) - 1]
    return {str(i + 1): {"max": n, "used": 0} for i, n in enumerate(counts)}


def default_spells(archetype: str) -> list[str]:
    """Автовыбор заклинаний: первые N фокусов и M заклинаний 1 круга из списка класса."""
    cantrips, spells = spell_pick_counts(archetype)
    return class_spells(archetype, 0)[:cantrips] + class_spells(archetype, 1)[:spells]


def new_5e_state(
    archetype: str, skills: list[str] | None = None, race: str = "", spells: list[str] | None = None
) -> dict:
    """Состояние 5e-персонажа; без выбора навыков/заклинаний — первые из списка класса."""
    cls = CLASSES[archetype]
    return {
        "skills": list(skills) if skills is not None else list(cls["skills"][:2]),
        "saves": list(cls["saves"]),
        "hit_dice": {"die": cls["hit_die"], "spent": 0},
        "slots": spell_slots_max(archetype, 1),
        "pending_asi": 0,
        "race": race,
        "spells": list(spells) if spells is not None else default_spells(archetype),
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

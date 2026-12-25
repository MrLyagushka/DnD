"""Demo-lite rules: abilities, archetypes, difficulty and character creation."""

from dataclasses import dataclass

ABILITIES: dict[str, str] = {
    "strength": "Сила",
    "dexterity": "Ловкость",
    "constitution": "Телосложение",
    "intelligence": "Интеллект",
    "wisdom": "Мудрость",
    "charisma": "Харизма",
}

DIFFICULTIES: dict[str, str] = {"easy": "Лёгкая", "normal": "Обычная", "hard": "Тяжёлая"}

DC_SHIFT: dict[str, int] = {"easy": -2, "normal": 0, "hard": 2}


def ability_modifier(score: int) -> int:
    """Return the DnD-style modifier for an ability score."""
    return (score - 10) // 2


@dataclass(frozen=True)
class Archetype:
    """A playable archetype of the demo system."""

    key: str
    name: str
    description: str
    stats: dict[str, int]
    max_hp: int
    abilities: list[str]
    inventory: list[str]


ARCHETYPES: dict[str, Archetype] = {
    a.key: a
    for a in [
        Archetype(
            key="warrior",
            name="Воин",
            description="Крепкая сталь и верный щит. Решает вопросы в ближнем бою.",
            stats={
                "strength": 16,
                "dexterity": 12,
                "constitution": 15,
                "intelligence": 8,
                "wisdom": 10,
                "charisma": 10,
            },
            max_hp=12,
            abilities=["Мощный удар", "Второе дыхание", "Стойкость"],
            inventory=["Меч", "Кольчуга", "Щит", "Зелье лечения"],
        ),
        Archetype(
            key="rogue",
            name="Плут",
            description="Тень в переулке: скрытность, ловушки и удар исподтишка.",
            stats={
                "strength": 10,
                "dexterity": 16,
                "constitution": 12,
                "intelligence": 12,
                "wisdom": 10,
                "charisma": 14,
            },
            max_hp=8,
            abilities=["Скрытая атака", "Ловкие руки", "Уклонение"],
            inventory=["Кинжалы", "Кожаный доспех", "Отмычки", "Верёвка"],
        ),
        Archetype(
            key="mage",
            name="Маг",
            description="Хрупкий, но опасный: огонь и щиты силой разума.",
            stats={
                "strength": 8,
                "dexterity": 12,
                "constitution": 10,
                "intelligence": 16,
                "wisdom": 14,
                "charisma": 12,
            },
            max_hp=6,
            abilities=["Огненная стрела", "Магический щит", "Фокусы"],
            inventory=["Посох", "Книга заклинаний", "Мантия", "Зелье лечения"],
        ),
        Archetype(
            key="ranger",
            name="Следопыт",
            description="Меткий глаз и знание троп. Хорош и в лесу, и в бою.",
            stats={
                "strength": 12,
                "dexterity": 14,
                "constitution": 13,
                "intelligence": 10,
                "wisdom": 16,
                "charisma": 10,
            },
            max_hp=10,
            abilities=["Меткий выстрел", "Чтение следов", "Выносливость"],
            inventory=["Лук", "Колчан стрел", "Короткий меч", "Походный набор"],
        ),
        Archetype(
            key="barbarian",
            name="Варвар",
            description="Ярость и грубая сила: ломает строй врага и держит удар.",
            stats={
                "strength": 15,
                "dexterity": 13,
                "constitution": 14,
                "intelligence": 8,
                "wisdom": 12,
                "charisma": 10,
            },
            max_hp=14,
            abilities=["Ярость", "Безрассудная атака", "Чувство опасности"],
            inventory=["Секира", "Метательные копья", "Шкуры", "Походный набор"],
        ),
        Archetype(
            key="bard",
            name="Бард",
            description="Слово, песня и хитрость: вдохновляет союзников и ломает планы врагов.",
            stats={
                "strength": 8,
                "dexterity": 14,
                "constitution": 13,
                "intelligence": 12,
                "wisdom": 10,
                "charisma": 15,
            },
            max_hp=10,
            abilities=["Вдохновение барда", "Песнь отдыха", "Мастер на все руки"],
            inventory=["Лютня", "Рапира", "Кожаный доспех", "Набор артиста"],
        ),
        Archetype(
            key="cleric",
            name="Жрец",
            description="Голос божества: лечит, карает и защищает верой.",
            stats={
                "strength": 13,
                "dexterity": 10,
                "constitution": 14,
                "intelligence": 8,
                "wisdom": 15,
                "charisma": 12,
            },
            max_hp=10,
            abilities=["Божественный канал", "Лечение ран", "Щит веры"],
            inventory=["Булава", "Чешуйчатый доспех", "Священный символ", "Щит"],
        ),
        Archetype(
            key="druid",
            name="Друид",
            description="Хранитель равновесия: магия природы и звериные формы.",
            stats={
                "strength": 8,
                "dexterity": 13,
                "constitution": 14,
                "intelligence": 12,
                "wisdom": 15,
                "charisma": 10,
            },
            max_hp=10,
            abilities=["Дикая форма", "Язык зверей и растений", "Магия природы"],
            inventory=["Деревянный посох", "Кожаный доспех", "Серп", "Набор травника"],
        ),
        Archetype(
            key="monk",
            name="Монах",
            description="Тело как оружие: скорость, дисциплина и удары без доспехов.",
            stats={
                "strength": 12,
                "dexterity": 15,
                "constitution": 13,
                "intelligence": 10,
                "wisdom": 14,
                "charisma": 8,
            },
            max_hp=10,
            abilities=["Боевые искусства", "Ци", "Движение без доспехов"],
            inventory=["Короткий меч", "Дротик", "Верёвка", "Походный набор"],
        ),
        Archetype(
            key="paladin",
            name="Паладин",
            description="Клятва и сталь: священная кара и защита слабых.",
            stats={
                "strength": 15,
                "dexterity": 10,
                "constitution": 13,
                "intelligence": 8,
                "wisdom": 12,
                "charisma": 14,
            },
            max_hp=12,
            abilities=["Божественная кара", "Наложение рук", "Божественное чувство"],
            inventory=["Двуручный меч", "Кольчуга", "Священный символ", "Походный набор"],
        ),
        Archetype(
            key="sorcerer",
            name="Чародей",
            description="Магия в крови: сырая сила заклинаний без книг и учителей.",
            stats={
                "strength": 8,
                "dexterity": 13,
                "constitution": 14,
                "intelligence": 10,
                "wisdom": 12,
                "charisma": 15,
            },
            max_hp=8,
            abilities=["Источник магии", "Метамагия", "Врождённые заклинания"],
            inventory=["Посох", "Кинжал", "Мантия", "Зелье лечения"],
        ),
        Archetype(
            key="warlock",
            name="Колдун",
            description="Сделка с покровителем: мистический заряд и тёмные дары.",
            stats={
                "strength": 8,
                "dexterity": 13,
                "constitution": 14,
                "intelligence": 10,
                "wisdom": 12,
                "charisma": 15,
            },
            max_hp=10,
            abilities=["Мистический заряд", "Дар покровителя", "Магия договора"],
            inventory=["Посох", "Кожаный доспех", "Кинжал", "Гримуар покровителя"],
        ),
    ]
}


def new_character(name: str, archetype: str, backstory: str = "", difficulty: str = "normal") -> dict:
    """Build the initial character fields from an archetype.

    Args:
        name: Character name (1–40 chars).
        archetype: Key from ARCHETYPES.
        backstory: Free-text backstory the narrator will weave into the world.
        difficulty: Key from DIFFICULTIES.

    Returns:
        Dict of Character column values (without user_id).

    Raises:
        ValueError: If name, archetype or difficulty is invalid.
    """
    name = name.strip()
    if not 1 <= len(name) <= 40:
        raise ValueError("имя должно быть от 1 до 40 символов")
    if archetype not in ARCHETYPES:
        raise ValueError(f"неизвестный архетип: {archetype}")
    if difficulty not in DIFFICULTIES:
        raise ValueError(f"неизвестная сложность: {difficulty}")
    if len(backstory) > 1000:
        raise ValueError("предыстория не длиннее 1000 символов")
    template = ARCHETYPES[archetype]
    return {
        "name": name,
        "archetype": archetype,
        "backstory": backstory.strip(),
        "difficulty": difficulty,
        "stats": dict(template.stats),
        "hp": template.max_hp,
        "max_hp": template.max_hp,
        "level": 1,
        "xp": 0,
        "abilities": list(template.abilities),
        "inventory": list(template.inventory),
    }

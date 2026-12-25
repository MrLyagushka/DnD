"""Tests for demo-lite rules and character creation."""

import pytest

from app.game.rules import ABILITIES, ARCHETYPES, ability_modifier, new_character


@pytest.mark.parametrize(("score", "expected"), [(10, 0), (16, 3), (8, -1), (1, -5), (20, 5)])
def test_ability_modifier(score: int, expected: int) -> None:
    assert ability_modifier(score) == expected


def test_all_archetypes_are_valid() -> None:
    assert set(ARCHETYPES) == {
        "warrior",
        "rogue",
        "mage",
        "ranger",
        "barbarian",
        "bard",
        "cleric",
        "druid",
        "monk",
        "paladin",
        "sorcerer",
        "warlock",
    }
    for archetype in ARCHETYPES.values():
        assert set(archetype.stats) == set(ABILITIES)
        assert 3 <= len(archetype.abilities) <= 5
        assert archetype.max_hp > 0
        fields = new_character("Тест", archetype.key)
        assert fields["hp"] == fields["max_hp"] == archetype.max_hp
        assert fields["level"] == 1
        assert fields["xp"] == 0


def test_new_character_strips_and_keeps_backstory() -> None:
    fields = new_character("  Лягуш  ", "rogue", backstory="  Вырос в порту.  ", difficulty="hard")
    assert fields["name"] == "Лягуш"
    assert fields["backstory"] == "Вырос в порту."
    assert fields["difficulty"] == "hard"
    assert fields["stats"]["dexterity"] == 16


def test_new_character_copies_mutable_fields() -> None:
    first = new_character("А", "warrior")
    first["inventory"].append("Лук")
    second = new_character("Б", "warrior")
    assert "Лук" not in second["inventory"]


@pytest.mark.parametrize(
    ("name", "archetype", "difficulty"),
    [
        ("", "warrior", "normal"),
        ("И" * 41, "warrior", "normal"),
        ("Ок", "titan", "normal"),
        ("Ок", "warrior", "nightmare"),
    ],
)
def test_invalid_creation(name: str, archetype: str, difficulty: str) -> None:
    with pytest.raises(ValueError):
        new_character(name, archetype, difficulty=difficulty)


def test_backstory_too_long() -> None:
    with pytest.raises(ValueError):
        new_character("Ок", "mage", backstory="я" * 1001)

"""Unit tests for the 5e core rules: skills, proficiency, XP table, slots, level-ups."""

from types import SimpleNamespace

from app.game.rules import ABILITIES
from app.game.rules5e import (
    ASI_LEVELS,
    CLASSES,
    SKILLS,
    XP_THRESHOLDS,
    award_xp_5e,
    level_for_xp,
    new_5e_state,
    proficiency_bonus,
    spell_slots_max,
    starting_hp_5e,
    xp_to_next_5e,
)


def test_skills_are_18_with_valid_abilities() -> None:
    assert len(SKILLS) == 18
    assert all(ability in ABILITIES for _, ability in SKILLS.values())
    assert SKILLS["athletics"] == ("Атлетика", "strength")
    assert SKILLS["stealth"] == ("Скрытность", "dexterity")
    assert SKILLS["arcana"] == ("Магия", "intelligence")
    assert SKILLS["perception"] == ("Восприятие", "wisdom")
    assert SKILLS["persuasion"] == ("Убеждение", "charisma")


def test_proficiency_bonus_by_level() -> None:
    assert [proficiency_bonus(lvl) for lvl in (1, 4, 5, 8, 9, 12, 13, 16, 17, 20)] == [2, 2, 3, 3, 4, 4, 5, 5, 6, 6]


def test_level_for_xp_thresholds() -> None:
    assert level_for_xp(0) == 1
    assert level_for_xp(299) == 1
    assert level_for_xp(300) == 2
    assert level_for_xp(900) == 3
    assert level_for_xp(2700) == 4
    assert level_for_xp(355000) == 20
    assert level_for_xp(10**9) == 20
    assert len(XP_THRESHOLDS) == 20


def test_xp_to_next_5e() -> None:
    assert xp_to_next_5e(1, 0) == 300
    assert xp_to_next_5e(2, 400) == 500
    assert xp_to_next_5e(20, 355000) == 0


def test_spell_slots_tables() -> None:
    assert spell_slots_max("mage", 1) == {"1": {"max": 2, "used": 0}}
    assert spell_slots_max("mage", 3) == {"1": {"max": 4, "used": 0}, "2": {"max": 2, "used": 0}}
    assert spell_slots_max("ranger", 1) == {}
    assert spell_slots_max("ranger", 2) == {"1": {"max": 2, "used": 0}}
    assert spell_slots_max("warrior", 5) == {}
    assert spell_slots_max("mage", 20)["9"] == {"max": 1, "used": 0}


def test_new_5e_state_presets() -> None:
    state = new_5e_state("warrior")
    assert state["skills"] == ["acrobatics", "animal_handling"]
    assert state["saves"] == ["strength", "constitution"]
    assert state["hit_dice"] == {"die": 10, "spent": 0}
    assert state["pending_asi"] == 0
    assert state["race"] == ""
    assert new_5e_state("mage")["slots"] == {"1": {"max": 2, "used": 0}}
    assert set(CLASSES) == {"warrior", "rogue", "mage", "ranger"}
    assert new_5e_state("warrior", ["athletics", "intimidation"], "elf")["skills"] == ["athletics", "intimidation"]
    assert new_5e_state("warrior", race="elf")["race"] == "elf"


def test_starting_hp_5e() -> None:
    from app.game.rules import ARCHETYPES

    for key, cls in CLASSES.items():
        stats = ARCHETYPES[key].stats
        expected = cls["hit_die"] + (stats["constitution"] - 10) // 2
        assert starting_hp_5e(key, stats) == expected


def _warrior() -> SimpleNamespace:
    return SimpleNamespace(archetype="warrior", stats={"constitution": 15}, level=1, xp=0, hp=12, max_hp=12)


def test_award_xp_5e_multilevel_and_asi() -> None:
    character = _warrior()
    state = new_5e_state("warrior")
    data = award_xp_5e(character, state, 2700)
    assert character.level == 4
    assert data["leveled_up"] is True
    # средний хит: 10//2+1 + модификатор телосложения (+2) = 8 за уровень
    assert character.max_hp == 12 + 8 * 3
    assert character.hp == character.max_hp
    assert state["pending_asi"] == 1
    assert data["xp_to_next"] == 6500 - 2700
    assert 4 in ASI_LEVELS


def test_award_xp_5e_updates_slots() -> None:
    character = SimpleNamespace(archetype="mage", stats={"constitution": 10}, level=1, xp=0, hp=6, max_hp=6)
    state = new_5e_state("mage")
    state["slots"]["1"]["used"] = 2
    award_xp_5e(character, state, 900)
    assert character.level == 3
    assert state["slots"] == {"1": {"max": 4, "used": 2}, "2": {"max": 2, "used": 0}}
    # потраченные ячейки не превышают новый максимум
    assert character.max_hp == 6 + (6 // 2 + 1) * 2

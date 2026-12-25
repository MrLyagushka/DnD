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


def test_pact_slots_warlock() -> None:
    assert spell_slots_max("warlock", 1) == {"1": {"max": 1, "used": 0}}
    assert spell_slots_max("warlock", 2) == {"1": {"max": 2, "used": 0}}
    assert spell_slots_max("warlock", 3) == {"2": {"max": 2, "used": 0}}
    assert spell_slots_max("warlock", 11) == {"5": {"max": 3, "used": 0}}
    assert spell_slots_max("warlock", 17) == {"5": {"max": 4, "used": 0}}


def test_new_5e_state_presets() -> None:
    state = new_5e_state("warrior")
    assert state["skills"] == ["acrobatics", "animal_handling"]
    assert state["saves"] == ["strength", "constitution"]
    assert state["hit_dice"] == {"die": 10, "spent": 0}
    assert state["pending_asi"] == 0
    assert state["race"] == ""
    assert state["spells"] == []
    assert new_5e_state("mage")["slots"] == {"1": {"max": 2, "used": 0}}
    assert new_5e_state("mage")["spells"] == ["fire_bolt", "ray_of_frost", "magic_missile", "shield"]
    assert new_5e_state("ranger")["spells"] == ["detect_magic", "fog_cloud"]
    assert set(CLASSES) == {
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
    assert new_5e_state("warrior", ["athletics", "intimidation"], "elf")["skills"] == ["athletics", "intimidation"]
    assert new_5e_state("warrior", race="elf")["race"] == "elf"
    assert new_5e_state("mage", spells=["light", "sleep"])["spells"] == ["light", "sleep"]


def test_point_buy_validation() -> None:
    from app.game.rules5e import POINT_BUY, point_buy_spent, valid_point_buy

    array = {"strength": 15, "dexterity": 14, "constitution": 13, "intelligence": 10, "wisdom": 12, "charisma": 8}
    assert point_buy_spent(array) == 27
    assert valid_point_buy(array)
    assert valid_point_buy(dict.fromkeys(array, 8))
    assert not valid_point_buy(dict.fromkeys(array, 14))  # 42 очка > 27
    assert not valid_point_buy({**array, "strength": 16})  # вне диапазона 8–15
    assert not valid_point_buy({k: v for k, v in array.items() if k != "charisma"})
    assert POINT_BUY["budget"] == 27


def test_spell_pick_counts() -> None:
    from app.game.rules5e import spell_pick_counts

    assert spell_pick_counts("mage") == (2, 2)
    assert spell_pick_counts("warlock") == (2, 2)
    assert spell_pick_counts("ranger") == (0, 2)
    assert spell_pick_counts("paladin") == (0, 2)
    assert spell_pick_counts("warrior") == (0, 0)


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


def test_new_races_bonuses_and_flexible() -> None:
    from app.game.rules5e import RACES, apply_race_bonuses, default_race_plus, valid_race_plus

    assert set(RACES) == {
        "human",
        "elf",
        "dwarf",
        "halfling",
        "half_orc",
        "tiefling",
        "half_elf",
        "dragonborn",
        "rock_gnome",
        "forest_gnome",
        "drow",
    }
    stats = dict.fromkeys(ABILITIES, 10)
    assert apply_race_bonuses(stats, "rock_gnome")["intelligence"] == 12
    assert apply_race_bonuses(stats, "rock_gnome")["constitution"] == 11
    assert apply_race_bonuses(stats, "forest_gnome")["dexterity"] == 11
    assert apply_race_bonuses(stats, "drow")["dexterity"] == 12
    assert apply_race_bonuses(stats, "drow")["charisma"] == 11
    assert apply_race_bonuses(stats, "dragonborn")["strength"] == 12
    half = apply_race_bonuses(stats, "half_elf", ["constitution", "wisdom"])
    assert half["charisma"] == 12 and half["constitution"] == 11 and half["wisdom"] == 11
    assert half["strength"] == 10
    default = apply_race_bonuses(stats, "half_elf")
    assert default["strength"] == 11 and default["dexterity"] == 11 and default["charisma"] == 12
    assert default_race_plus("half_elf") == ["strength", "dexterity"]
    assert default_race_plus("elf") == []
    assert valid_race_plus("half_elf", ["strength", "wisdom"])
    assert not valid_race_plus("half_elf", ["charisma", "strength"])
    assert not valid_race_plus("half_elf", ["strength", "strength"])
    assert not valid_race_plus("half_elf", ["strength"])
    assert not valid_race_plus("elf", ["strength", "wisdom"])


def test_dragonborn_traits() -> None:
    from app.game.rules5e import DRAGON_ANCESTRIES, race_traits

    assert len(DRAGON_ANCESTRIES) == 10
    assert race_traits("dragonborn") == []
    traits = race_traits("dragonborn", "red")
    assert any("2d6" in t and "огонь" in t for t in traits)
    assert any("Сопротивление урону: огонь" in t for t in traits)
    assert any("Тёмное зрение 120 фт" in t for t in race_traits("drow"))


def test_subclasses_and_feature_gates() -> None:
    from app.game.rules5e import SUBCLASSES, champion_crit_min, subclass_features, subclass_grant_level

    assert set(SUBCLASSES) == set(CLASSES)
    assert all(len(subs) == 2 for subs in SUBCLASSES.values())
    assert subclass_grant_level("warrior", "champion") == 3
    assert subclass_grant_level("cleric", "life") == 1
    assert subclass_grant_level("mage", "evocation") == 2
    assert subclass_features("warrior", "champion", 1) == []
    assert [f["name"] for f in subclass_features("warrior", "champion", 3)] == ["Улучшенный крит"]
    assert len(subclass_features("warrior", "champion", 20)) == 5
    assert champion_crit_min("warrior", "champion", 1) == 20
    assert champion_crit_min("warrior", "champion", 3) == 19
    assert champion_crit_min("warrior", "champion", 15) == 18
    assert champion_crit_min("warrior", "battle_master", 20) == 20
    assert champion_crit_min("rogue", "thief", 20) == 20


def test_innate_cantrips_and_default_subclass() -> None:
    assert new_5e_state("warrior")["subclass"] == "champion"
    assert new_5e_state("warrior", race="drow")["spells"] == ["dancing_lights"]
    assert new_5e_state("mage", race="forest_gnome")["spells"][-1] == "minor_illusion"
    assert new_5e_state("warrior", subclass="battle_master")["subclass"] == "battle_master"
    assert new_5e_state("warrior", race="half_elf")["race_plus"] == ["strength", "dexterity"]
    assert new_5e_state("warrior", race="half_elf", race_plus=["constitution", "wisdom"])["race_plus"] == [
        "constitution",
        "wisdom",
    ]


def test_draconic_hp_per_level() -> None:
    stats = dict.fromkeys(ABILITIES, 10)
    assert starting_hp_5e("sorcerer", stats, "draconic") == starting_hp_5e("sorcerer", stats) + 1
    character = SimpleNamespace(archetype="sorcerer", stats={"constitution": 10}, level=1, xp=0, hp=7, max_hp=7)
    state = new_5e_state("sorcerer", subclass="draconic")
    award_xp_5e(character, state, 900)
    assert character.level == 3
    # d6//2+1 = 4, +1 за драконью стойкость, за каждый из 2 новых уровней
    assert character.max_hp == 7 + 5 * 2

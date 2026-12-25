"""Гибкое создание 5e-персонажа: покупка очков, раса, навыки, заклинания; демо не затрагивается."""

from pathlib import Path

from app.game.rules import ARCHETYPES
from tests.test_5e import create_5e
from tests.test_game_api import AUTH, game_client

ARRAY = {"strength": 15, "dexterity": 14, "constitution": 13, "intelligence": 10, "wisdom": 12, "charisma": 8}


async def test_custom_array_race_and_skills(tmp_path: Path) -> None:
    async with game_client(tmp_path) as client:
        sheet = await create_5e(client, stats=ARRAY, race="half_orc", skills=["athletics", "intimidation"])
        assert sheet["stats"]["strength"] == 17  # 15 + 2 (полуорк)
        assert sheet["stats"]["constitution"] == 14  # 13 + 1
        assert sheet["hp"] == sheet["max_hp"] == 12  # d10 + модификатор телосложения +2
        assert sheet["race_name"] == "Полуорк"
        proficient = {s["key"] for s in sheet["skills"] if s["proficient"]}
        assert proficient == {"athletics", "intimidation"}
        assert (await client.get("/api/character", headers=AUTH)).json() == sheet


async def test_human_race_plus_one_to_all(tmp_path: Path) -> None:
    async with game_client(tmp_path) as client:
        sheet = await create_5e(client, stats=ARRAY, race="human")
        assert sheet["stats"] == {key: value + 1 for key, value in ARRAY.items()}
        assert sheet["race_name"] == "Человек"


async def test_invalid_point_buy_rejected(tmp_path: Path) -> None:
    async with game_client(tmp_path) as client:
        for stats in (
            dict.fromkeys(ARRAY, 15),  # 54 очка > 27
            dict.fromkeys(ARRAY, 14),  # 42 очка > 27
            {**ARRAY, "strength": 16},  # вне диапазона 8–15
            {**ARRAY, "strength": 7},
            {key: value for key, value in ARRAY.items() if key != "charisma"},
        ):
            response = await client.post(
                "/api/character",
                json={"name": "Лягуш", "archetype": "warrior", "system": "5e", "stats": stats},
                headers=AUTH,
            )
            assert response.status_code == 422, stats


async def test_cheap_point_buy_allowed(tmp_path: Path) -> None:
    async with game_client(tmp_path) as client:
        stats = dict.fromkeys(ARRAY, 10)  # 12 очков из 27 — остаток можно не тратить
        sheet = await create_5e(client, stats=stats)
        assert sheet["stats"] == stats


async def test_invalid_skills_rejected(tmp_path: Path) -> None:
    async with game_client(tmp_path) as client:
        for skills in (
            ["athletics", "intimidation", "perception"],
            ["arcana", "history"],
            ["athletics", "athletics"],
        ):
            response = await client.post(
                "/api/character",
                json={"name": "Лягуш", "archetype": "warrior", "system": "5e", "skills": skills},
                headers=AUTH,
            )
            assert response.status_code == 422, skills


async def test_invalid_race_rejected(tmp_path: Path) -> None:
    async with game_client(tmp_path) as client:
        response = await client.post(
            "/api/character",
            json={"name": "Лягуш", "archetype": "warrior", "system": "5e", "race": "orc"},
            headers=AUTH,
        )
        assert response.status_code == 422


async def test_demo_ignores_flexible_fields(tmp_path: Path) -> None:
    async with game_client(tmp_path) as client:
        response = await client.post(
            "/api/character",
            json={
                "name": "Лягуш",
                "archetype": "warrior",
                "stats": ARRAY,
                "skills": ["arcana", "history"],
                "race": "elf",
            },
            headers=AUTH,
        )
        assert response.status_code == 201
        sheet = response.json()
        assert sheet["system"] == "demo"
        assert sheet["stats"] == ARCHETYPES["warrior"].stats
        assert "skills" not in sheet and "race_name" not in sheet


async def test_rules_exposes_point_buy_races_classes_and_spells(tmp_path: Path) -> None:
    async with game_client(tmp_path) as client:
        data = (await client.get("/api/rules")).json()
        assert data["point_buy"]["budget"] == 27
        assert data["point_buy"]["costs"]["15"] == 9 or data["point_buy"]["costs"][15] == 9
        assert len(data["races"]) == 6
        assert data["races"]["half_orc"]["bonuses"] == {"strength": 2, "constitution": 1}
        assert len(data["classes"]) == 12
        assert len(data["classes"]["warrior"]["skills"]) == 8
        assert len(data["classes"]["rogue"]["skills"]) == 11
        assert len(data["classes"]["bard"]["skills"]) == 18
        assert data["classes"]["warlock"]["casting"]["table"] == "pact"
        assert data["spells"]["hex"]["classes"] == ["warlock"]
        assert data["spells"]["eldritch_blast"]["level"] == 0


async def test_new_classes_create_with_presets(tmp_path: Path) -> None:
    async with game_client(tmp_path / "cleric") as client:
        sheet = await create_5e(client, "cleric")
        assert sheet["class_name"] == "Жрец"
        assert sheet["casting_ability"] == "wisdom"
        assert sheet["hp"] == 10  # d8 + телосложение 14 (+2)
        assert {s["key"] for s in sheet["spells"]} == {"light", "mending", "detect_magic", "burning_hands"}
    async with game_client(tmp_path / "barbarian") as client:
        sheet = await create_5e(client, "barbarian")
        assert sheet["class_name"] == "Варвар"
        assert sheet["hp"] == 14  # d12 + 2
        assert sheet["spells"] == []


async def test_spell_choice_validated(tmp_path: Path) -> None:
    async with game_client(tmp_path) as client:
        sheet = await create_5e(client, "mage", spells=["light", "fire_bolt", "sleep", "shield"])
        assert {s["key"] for s in sheet["spells"]} == {"light", "fire_bolt", "sleep", "shield"}
        for spells in (
            ["fire_bolt", "ray_of_frost", "magic_missile"],  # не хватает 1 круга
            ["fire_bolt", "ray_of_frost", "magic_missile", "shield", "sleep"],  # лишнее
            ["fire_bolt", "ray_of_frost", "magic_missile", "hex"],  # чужое заклинание
            ["fire_bolt", "fire_bolt", "magic_missile", "shield"],  # дубль
            ["fire_bolt", "ray_of_frost", "magic_missile", "nope"],  # неизвестное
        ):
            response = await client.post(
                "/api/character",
                json={"name": "Лягуш", "archetype": "mage", "system": "5e", "spells": spells},
                headers=AUTH,
            )
            assert response.status_code == 422, spells
        response = await client.post(
            "/api/character",
            json={"name": "Лягуш", "archetype": "warrior", "system": "5e", "spells": ["light"]},
            headers=AUTH,
        )
        assert response.status_code == 422
    async with game_client(tmp_path / "ranger") as client:
        sheet = await create_5e(client, "ranger", spells=["hunters_mark", "cure_wounds"])
        assert {s["key"] for s in sheet["spells"]} == {"hunters_mark", "cure_wounds"}
        assert sheet["spell_slots"] == {}  # полукастер: ячейки со 2 уровня

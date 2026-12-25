"""Гибкое создание 5e-персонажа: стандартный массив, раса, выбор навыков; демо не затрагивается."""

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


async def test_invalid_array_rejected(tmp_path: Path) -> None:
    async with game_client(tmp_path) as client:
        duplicates = dict.fromkeys(ARRAY, 15)
        response = await client.post(
            "/api/character",
            json={"name": "Лягуш", "archetype": "warrior", "system": "5e", "stats": duplicates},
            headers=AUTH,
        )
        assert response.status_code == 422
        missing = {key: value for key, value in ARRAY.items() if key != "charisma"}
        response = await client.post(
            "/api/character",
            json={"name": "Лягуш", "archetype": "warrior", "system": "5e", "stats": missing},
            headers=AUTH,
        )
        assert response.status_code == 422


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


async def test_rules_exposes_array_races_and_class_skills(tmp_path: Path) -> None:
    async with game_client(tmp_path) as client:
        data = (await client.get("/api/rules")).json()
        assert data["standard_array"] == [15, 14, 13, 12, 10, 8]
        assert len(data["races"]) == 6
        assert data["races"]["half_orc"]["bonuses"] == {"strength": 2, "constitution": 1}
        assert len(data["classes"]["warrior"]["skills"]) == 8
        assert len(data["classes"]["rogue"]["skills"]) == 11

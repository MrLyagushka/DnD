"""Tests for the game API: rules, character creation and rolls."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx

from app.config import Settings
from app.main import create_app
from tests.test_auth import BOT_TOKEN, base_fields, make_init_data

AUTH = {"Authorization": f"tma {make_init_data(base_fields(), BOT_TOKEN)}"}


@asynccontextmanager
async def game_client(tmp_path: Path) -> AsyncIterator[httpx.AsyncClient]:
    """Client with the app lifespan running against a temporary SQLite DB."""
    application = create_app(
        Settings(_env_file=None, bot_token=BOT_TOKEN, data_dir=str(tmp_path), static_dir=str(tmp_path / "no-static"))
    )
    async with application.router.lifespan_context(application):
        transport = httpx.ASGITransport(app=application)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


async def test_rules_is_public(tmp_path: Path) -> None:
    async with game_client(tmp_path) as client:
        response = await client.get("/api/rules")
    assert response.status_code == 200
    data = response.json()
    assert len(data["archetypes"]) == 12
    assert data["abilities"]["strength"] == "Сила"
    assert set(data["difficulties"]) == {"easy", "normal", "hard"}


async def test_create_and_get_character(tmp_path: Path) -> None:
    async with game_client(tmp_path) as client:
        created = await client.post(
            "/api/character",
            json={"name": "Лягуш", "archetype": "warrior", "backstory": "Из болота.", "difficulty": "hard"},
            headers=AUTH,
        )
        assert created.status_code == 201
        sheet = created.json()
        assert sheet["name"] == "Лягуш"
        assert sheet["archetype_name"] == "Воин"
        assert sheet["modifiers"]["strength"] == 3
        assert sheet["hp"] == sheet["max_hp"] == 12

        fetched = await client.get("/api/character", headers=AUTH)
        assert fetched.status_code == 200
        assert fetched.json() == sheet

        duplicate = await client.post("/api/character", json={"name": "Другой", "archetype": "mage"}, headers=AUTH)
        assert duplicate.status_code == 409


async def test_character_requires_auth(tmp_path: Path) -> None:
    async with game_client(tmp_path) as client:
        assert (await client.get("/api/character")).status_code == 401
        assert (await client.get("/api/character", headers={"Authorization": "tma garbage"})).status_code == 401


async def test_missing_character_404(tmp_path: Path) -> None:
    async with game_client(tmp_path) as client:
        assert (await client.get("/api/character", headers=AUTH)).status_code == 404
        roll = await client.post("/api/game/roll", json={"kind": "check"}, headers=AUTH)
        assert roll.status_code == 404


async def test_check_and_dice_rolls(tmp_path: Path) -> None:
    async with game_client(tmp_path) as client:
        await client.post("/api/character", json={"name": "Тест", "archetype": "rogue"}, headers=AUTH)

        check = await client.post(
            "/api/game/roll",
            json={"kind": "check", "ability": "dexterity", "dc": 12, "advantage": True},
            headers=AUTH,
        )
        assert check.status_code == 200
        data = check.json()
        assert data["kind"] == "check"
        assert data["ability_name"] == "Ловкость"
        assert len(data["result"]["rolls"]) == 2
        assert data["result"]["modifier"] == 3

        dice = await client.post("/api/game/roll", json={"kind": "dice", "notation": "2d6+1"}, headers=AUTH)
        assert dice.status_code == 200
        result = dice.json()["result"]
        assert 3 <= result["total"] <= 13
        assert result["total"] == sum(result["rolls"]) + 1


async def test_invalid_roll_params(tmp_path: Path) -> None:
    async with game_client(tmp_path) as client:
        await client.post("/api/character", json={"name": "Тест", "archetype": "mage"}, headers=AUTH)
        bad_ability = await client.post("/api/game/roll", json={"kind": "check", "ability": "luck"}, headers=AUTH)
        assert bad_ability.status_code == 422
        bad_dice = await client.post("/api/game/roll", json={"kind": "dice", "notation": "кубик"}, headers=AUTH)
        assert bad_dice.status_code == 422


async def test_invalid_character_creation(tmp_path: Path) -> None:
    async with game_client(tmp_path) as client:
        response = await client.post("/api/character", json={"name": "Тест", "archetype": "titan"}, headers=AUTH)
        assert response.status_code == 422

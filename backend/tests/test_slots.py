"""Game slots: create/switch/delete, per-slot isolation, slot cap, legacy migration."""

import json
import sqlite3
from pathlib import Path

from app.game.rules import ARCHETYPES
from tests.test_chat import AUTH, FakeLLM, chat_client, create_character, text_chunk


async def test_slots_lifecycle_and_isolation(tmp_path: Path) -> None:
    llm = FakeLLM([[text_chunk("Первая сцена.")], [text_chunk("Вторая сцена.")]])
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_character(client)
        await client.post("/api/game/turn", json={"text": ""}, headers=AUTH)

        slots = (await client.get("/api/slots", headers=AUTH)).json()
        assert slots["max_slots"] == 5
        assert len(slots["slots"]) == 1 and slots["slots"][0]["active"]
        first_id = slots["slots"][0]["id"]
        assert slots["slots"][0]["character"]["name"] == "Лягуш"
        assert slots["slots"][0]["name"] == "Лягуш"

        new = await client.post("/api/slots", json={}, headers=AUTH)
        assert new.status_code == 201
        second_id = new.json()["id"]
        assert new.json()["active"] and new.json()["character"] is None
        assert (await client.get("/api/character", headers=AUTH)).status_code == 404
        assert (await client.get("/api/game/history", headers=AUTH)).json() == {"messages": []}

        await client.post("/api/character", json={"name": "Вторая", "archetype": "mage"}, headers=AUTH)
        await client.post("/api/game/turn", json={"text": ""}, headers=AUTH)
        hist2 = (await client.get("/api/game/history", headers=AUTH)).json()["messages"]
        assert any("Вторая сцена." in m["content"] for m in hist2)

        selected = await client.post(f"/api/slots/{first_id}/select", headers=AUTH)
        assert selected.json() == {"ok": True, "active_campaign_id": first_id}
        hist1 = (await client.get("/api/game/history", headers=AUTH)).json()["messages"]
        assert any("Первая сцена." in m["content"] for m in hist1)
        assert not any("Вторая сцена." in m["content"] for m in hist1)
        assert (await client.get("/api/character", headers=AUTH)).json()["name"] == "Лягуш"

        deleted = await client.delete(f"/api/slots/{second_id}", headers=AUTH)
        assert deleted.json() == {"ok": True, "active_campaign_id": first_id}
        slots = (await client.get("/api/slots", headers=AUTH)).json()
        assert [s["id"] for s in slots["slots"]] == [first_id]


async def test_slot_cap(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([])) as (client, _app):
        await create_character(client)
        for _ in range(4):
            assert (await client.post("/api/slots", json={}, headers=AUTH)).status_code == 201
        over = await client.post("/api/slots", json={}, headers=AUTH)
        assert over.status_code == 409
        assert "лимит" in over.json()["detail"]


async def test_delete_active_falls_back_to_remaining(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([])) as (client, _app):
        await create_character(client)
        first_id = (await client.get("/api/slots", headers=AUTH)).json()["slots"][0]["id"]
        second_id = (await client.post("/api/slots", json={}, headers=AUTH)).json()["id"]
        await client.post("/api/character", json={"name": "Вторая", "archetype": "rogue"}, headers=AUTH)

        deleted = await client.delete(f"/api/slots/{second_id}", headers=AUTH)
        assert deleted.json()["active_campaign_id"] == first_id
        assert (await client.get("/api/character", headers=AUTH)).json()["name"] == "Лягуш"

        deleted = await client.delete(f"/api/slots/{first_id}", headers=AUTH)
        assert deleted.json()["active_campaign_id"] is None
        assert (await client.get("/api/character", headers=AUTH)).status_code == 404
        assert (await client.get("/api/slots", headers=AUTH)).json()["slots"] == []


async def test_foreign_slot_not_found(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([])) as (client, _app):
        assert (await client.post("/api/slots/999/select", headers=AUTH)).status_code == 404
        assert (await client.delete("/api/slots/999", headers=AUTH)).status_code == 404


def _make_legacy_db(path: Path) -> None:
    """Recreate the pre-slots schema: one character/campaign per user, unique user_id."""
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE users (id INTEGER PRIMARY KEY, tg_id BIGINT UNIQUE, username VARCHAR(64),
                            created_at DATETIME DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE campaigns (id INTEGER PRIMARY KEY, user_id INTEGER UNIQUE REFERENCES users(id),
                                model_mode VARCHAR(10) DEFAULT 'standard',
                                created_at DATETIME DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE characters (id INTEGER PRIMARY KEY, user_id INTEGER UNIQUE REFERENCES users(id),
                                 name VARCHAR(40), archetype VARCHAR(20), backstory TEXT, difficulty VARCHAR(10),
                                 stats JSON, hp INTEGER, max_hp INTEGER, level INTEGER, xp INTEGER,
                                 abilities JSON, inventory JSON, created_at DATETIME DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE messages (id INTEGER PRIMARY KEY, campaign_id INTEGER REFERENCES campaigns(id),
                               role VARCHAR(10), content TEXT, cards JSON,
                               created_at DATETIME DEFAULT CURRENT_TIMESTAMP);
        """
    )
    conn.execute("INSERT INTO users (id, tg_id, username) VALUES (1, 42, 'tester')")
    conn.execute("INSERT INTO campaigns (id, user_id) VALUES (1, 1)")
    conn.execute(
        "INSERT INTO characters (id, user_id, name, archetype, backstory, difficulty, stats, hp, max_hp, "
        "level, xp, abilities, inventory) VALUES (1, 1, 'Лягуш', 'warrior', '', 'normal', ?, 9, 12, 1, 0, ?, ?)",
        (
            json.dumps(ARCHETYPES["warrior"].stats),
            json.dumps(ARCHETYPES["warrior"].abilities),
            json.dumps(ARCHETYPES["warrior"].inventory),
        ),
    )
    conn.execute(
        "INSERT INTO messages (campaign_id, role, content, cards) VALUES (1, 'assistant', 'Старая история.', '[]')"
    )
    conn.commit()
    conn.close()


async def test_legacy_migration_preserves_game(tmp_path: Path) -> None:
    _make_legacy_db(tmp_path / "app.db")
    async with chat_client(tmp_path, FakeLLM([])) as (client, _app):
        sheet = (await client.get("/api/character", headers=AUTH)).json()
        assert sheet["name"] == "Лягуш" and sheet["hp"] == 9 and sheet["max_hp"] == 12
        assert sheet["system"] == "demo"  # колонка system добавлена ALTERом со значением по умолчанию
        history = (await client.get("/api/game/history", headers=AUTH)).json()["messages"]
        assert [m["content"] for m in history] == ["Старая история."]
        slots = (await client.get("/api/slots", headers=AUTH)).json()["slots"]
        assert len(slots) == 1 and slots[0]["active"] and slots[0]["name"] == "Лягуш"

        # unique-ограничение снято: вторая игра создаётся рядом со старой
        new = await client.post("/api/slots", json={}, headers=AUTH)
        assert new.status_code == 201
        assert (await client.get("/api/character", headers=AUTH)).status_code == 404

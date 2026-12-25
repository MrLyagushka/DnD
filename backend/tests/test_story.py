"""Story generation: редактируемая завязка, скрытый секрет мастера, промпт рассказчика."""

import json
from pathlib import Path

import pytest
from sqlalchemy import select

from app.api import story
from app.db.models import Campaign
from tests.test_chat import AUTH, FakeLLM, chat_client, sse_events, text_chunk

GOOD = json.dumps(
    {
        "title": "Тени болот",
        "story": "Туманный болотный город. Дети пропадают по ночам.",
        "secret": "Страж — брат героя.",
    },
    ensure_ascii=False,
)


@pytest.fixture(autouse=True)
def _clear_pending():
    story._pending_secrets.clear()
    yield
    story._pending_secrets.clear()


async def test_generate_returns_story_without_secret(tmp_path: Path) -> None:
    llm = FakeLLM([], summaries=[GOOD])
    async with chat_client(tmp_path, llm) as (client, _app):
        response = await client.post("/api/story/generate", json={"premise": "мрачные болота"}, headers=AUTH)
        assert response.status_code == 200
        data = response.json()
        assert data["title"] == "Тени болот"
        assert "пропадают" in data["story"]
        assert "secret" not in data
        assert llm.calls[0]["model"] == "qwen/qwen3.8-flash"
        assert "мрачные болота" in llm.calls[0]["messages"][-1]["content"]


async def test_generate_requires_auth(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([], summaries=[GOOD])) as (client, _app):
        assert (await client.post("/api/story/generate", json={"premise": "болота"})).status_code == 401


async def test_generate_503_without_llm(tmp_path: Path) -> None:
    async with chat_client(tmp_path) as (client, _app):
        assert (await client.post("/api/story/generate", json={"premise": "болота"}, headers=AUTH)).status_code == 503


async def test_generate_422_on_blank_premise(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([], summaries=[GOOD])) as (client, _app):
        assert (await client.post("/api/story/generate", json={"premise": "   "}, headers=AUTH)).status_code == 422


async def test_generate_502_on_garbage(tmp_path: Path) -> None:
    llm = FakeLLM([], summaries=["это не json"])
    async with chat_client(tmp_path, llm) as (client, _app):
        assert (await client.post("/api/story/generate", json={"premise": "болота"}, headers=AUTH)).status_code == 502


async def test_generate_parses_code_fence(tmp_path: Path) -> None:
    llm = FakeLLM([], summaries=["```json\n" + GOOD + "\n```"])
    async with chat_client(tmp_path, llm) as (client, _app):
        response = await client.post("/api/story/generate", json={"premise": "болота"}, headers=AUTH)
        assert response.status_code == 200
        assert response.json()["title"] == "Тени болот"


async def test_create_with_story_persists_secret_server_side(tmp_path: Path) -> None:
    llm = FakeLLM([], summaries=[GOOD])
    async with chat_client(tmp_path, llm) as (client, app):
        await client.post("/api/story/generate", json={"premise": "болота"}, headers=AUTH)
        response = await client.post(
            "/api/character",
            json={
                "name": "Лягуш",
                "archetype": "warrior",
                "story": "Отредактированная завязка.",
                "story_title": "Тени болот",
            },
            headers=AUTH,
        )
        assert response.status_code == 201
        sheet = response.json()
        assert "dm_secret" not in sheet and "secret" not in sheet
        fetched = (await client.get("/api/character", headers=AUTH)).json()
        assert "dm_secret" not in fetched and "secret" not in fetched
        async with app.state.sessionmaker() as session:
            campaign = (await session.execute(select(Campaign))).scalar_one()
        assert campaign.story == "Отредактированная завязка."
        assert campaign.dm_secret == "Страж — брат героя."
        assert campaign.name == "Тени болот"
        slots = (await client.get("/api/slots", headers=AUTH)).json()["slots"]
        assert slots[0]["name"] == "Тени болот"


async def test_secret_and_story_in_intro_prompt(tmp_path: Path) -> None:
    llm = FakeLLM([[text_chunk("Добро пожаловать в болота.")]], summaries=[GOOD])
    async with chat_client(tmp_path, llm) as (client, _app):
        await client.post("/api/story/generate", json={"premise": "болота"}, headers=AUTH)
        await client.post(
            "/api/character",
            json={"name": "Лягуш", "archetype": "warrior", "story": "Туманный город.", "story_title": "Тени"},
            headers=AUTH,
        )
        response = await client.post("/api/game/turn", json={"text": ""}, headers=AUTH)
        events = sse_events(response.text)
        assert events[-1]["type"] == "done"
        prompt = llm.calls[1]["messages"][0]["content"]
        assert "Завязка кампании" in prompt and "Туманный город." in prompt
        assert "Секрет мастера" in prompt and "Страж — брат героя." in prompt
        assert "НИКОГДА не раскрывай секрет" in prompt
        streamed = "".join(e["text"] for e in events if e["type"] == "delta")
        assert "Страж — брат героя." not in streamed


async def test_create_without_generation_has_no_secret(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([])) as (client, app):
        await client.post(
            "/api/character", json={"name": "Лягуш", "archetype": "warrior", "story": "Просто завязка."}, headers=AUTH
        )
        async with app.state.sessionmaker() as session:
            campaign = (await session.execute(select(Campaign))).scalar_one()
        assert campaign.story == "Просто завязка."
        assert campaign.dm_secret == ""


async def test_empty_story_drops_secret(tmp_path: Path) -> None:
    llm = FakeLLM([], summaries=[GOOD])
    async with chat_client(tmp_path, llm) as (client, app):
        await client.post("/api/story/generate", json={"premise": "болота"}, headers=AUTH)
        await client.post("/api/character", json={"name": "Лягуш", "archetype": "warrior", "story": "  "}, headers=AUTH)
        async with app.state.sessionmaker() as session:
            campaign = (await session.execute(select(Campaign))).scalar_one()
        assert campaign.story == ""
        assert campaign.dm_secret == ""

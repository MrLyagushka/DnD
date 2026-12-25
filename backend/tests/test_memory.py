"""Tests for stage 3 memory: scene summaries, arc compression, prompt budget guard."""

from pathlib import Path

from fastapi import FastAPI
from sqlalchemy import func, select

from app.db.models import Campaign, Message, SceneSummary
from app.memory.summarizer import PROMPT_CHAR_BUDGET
from tests.test_chat import AUTH, FakeLLM, chat_client, create_character, sse_events, text_chunk


async def _campaign_id(app: FastAPI) -> int:
    async with app.state.sessionmaker() as session:
        return (await session.execute(select(Campaign.id))).scalar_one()


async def _seed_messages(app: FastAPI, count: int, size: int = 10) -> None:
    campaign_id = await _campaign_id(app)
    async with app.state.sessionmaker() as session:
        existing = (
            await session.execute(select(func.count(Message.id)).where(Message.campaign_id == campaign_id))
        ).scalar_one()
        for i in range(count):
            session.add(
                Message(
                    campaign_id=campaign_id,
                    role="user" if i % 2 == 0 else "assistant",
                    content=f"реплика {existing + i} " + "я" * size,
                )
            )
        await session.commit()


async def test_scene_summary_created_and_injected(tmp_path: Path) -> None:
    llm = FakeLLM(
        [[text_chunk("Пролог.")], [text_chunk("Ход.")], [text_chunk("Продолжение.")]],
        summaries=["Герой пришёл в деревню и починил колодец."],
    )
    async with chat_client(tmp_path, llm) as (client, app):
        await create_character(client)
        await client.post("/api/game/turn", json={"text": ""}, headers=AUTH)
        await _seed_messages(app, 40)

        response = await client.post("/api/game/turn", json={"text": "Иду дальше"}, headers=AUTH)
        events = sse_events(response.text)
        assert events[-1]["type"] == "done"

        async with app.state.sessionmaker() as session:
            rows = (await session.execute(select(SceneSummary))).scalars().all()
            total = (await session.execute(select(func.count(Message.id)))).scalar_one()
        assert total == 44
        assert len(rows) == 1
        assert rows[0].level == 0
        assert rows[0].from_message_id == 1 and rows[0].to_message_id == 20
        assert rows[0].summary == "Герой пришёл в деревню и починил колодец."

        summary_calls = [c for c in llm.calls if not c.get("stream")]
        assert len(summary_calls) == 1
        assert summary_calls[0]["model"] == "qwen/qwen3.7-flash"
        assert "реплика 2" in summary_calls[0]["messages"][1]["content"]

        await client.post("/api/game/turn", json={"text": "Осматриваюсь"}, headers=AUTH)
        assert "Герой пришёл в деревню и починил колодец." in llm.calls[-1]["messages"][0]["content"]


async def test_arc_compression_hides_covered_scenes(tmp_path: Path) -> None:
    llm = FakeLLM(
        [[text_chunk("Пролог.")], [text_chunk("Ход.")], [text_chunk("Дальше.")]],
        summaries=["Арка: герой спас деревню и ушёл в горы."],
    )
    async with chat_client(tmp_path, llm) as (client, app):
        await create_character(client)
        await client.post("/api/game/turn", json={"text": ""}, headers=AUTH)
        campaign_id = await _campaign_id(app)
        async with app.state.sessionmaker() as session:
            for i in range(10):
                session.add(
                    SceneSummary(
                        campaign_id=campaign_id,
                        level=0,
                        from_message_id=100 + i * 10,
                        to_message_id=109 + i * 10,
                        summary=f"Сцена {i}: событие.",
                    )
                )
            await session.commit()

        await client.post("/api/game/turn", json={"text": "Иду дальше"}, headers=AUTH)
        async with app.state.sessionmaker() as session:
            arcs = (await session.execute(select(SceneSummary).where(SceneSummary.level == 1))).scalars().all()
        assert len(arcs) == 1
        assert arcs[0].from_message_id == 100 and arcs[0].to_message_id == 199
        assert arcs[0].summary == "Арка: герой спас деревню и ушёл в горы."

        await client.post("/api/game/turn", json={"text": "Осматриваюсь"}, headers=AUTH)
        system = llm.calls[-1]["messages"][0]["content"]
        assert "Арка: герой спас деревню и ушёл в горы." in system
        assert "Сцена 0: событие." not in system


async def test_prompt_budget_guard_shrinks_window(tmp_path: Path) -> None:
    llm = FakeLLM([[text_chunk("Пролог.")], [text_chunk("Ход.")]])
    async with chat_client(tmp_path, llm) as (client, app):
        await create_character(client)
        await client.post("/api/game/turn", json={"text": ""}, headers=AUTH)
        await _seed_messages(app, 30, size=2000)

        await client.post("/api/game/turn", json={"text": "Иду дальше"}, headers=AUTH)
        messages = llm.calls[-1]["messages"]
        assert sum(len(m["content"]) for m in messages) <= PROMPT_CHAR_BUDGET
        assert messages[0]["role"] == "system"
        assert messages[-1]["content"] == "Иду дальше"
        assert len(messages) >= 3


async def test_summary_failure_does_not_break_turn(tmp_path: Path) -> None:
    llm = FakeLLM([[text_chunk("Пролог.")], [text_chunk("Ход.")]], summaries=[])
    async with chat_client(tmp_path, llm) as (client, app):
        await create_character(client)
        await client.post("/api/game/turn", json={"text": ""}, headers=AUTH)
        await _seed_messages(app, 40)

        response = await client.post("/api/game/turn", json={"text": "Иду дальше"}, headers=AUTH)
        events = sse_events(response.text)
        assert events[-1]["type"] == "done"
        assert all(e["type"] != "error" for e in events)
        history = (await client.get("/api/game/history", headers=AUTH)).json()
        assert history["messages"][-1]["content"] == "Ход."

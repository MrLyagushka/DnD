"""Tests for the chat API: SSE turns, tool loop, persistence, settings."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import httpx
from fastapi import FastAPI

from app.config import Settings
from app.llm.prompts import build_system_prompt
from app.llm.sanitize import StreamSanitizer
from app.main import create_app
from tests.test_auth import BOT_TOKEN, base_fields, make_init_data

AUTH = {"Authorization": f"tma {make_init_data(base_fields(), BOT_TOKEN)}"}


def text_chunk(text: str) -> SimpleNamespace:
    return SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=text, tool_calls=None))])


def tool_chunk(index: int, call_id: str, name: str, arguments: str) -> SimpleNamespace:
    call = SimpleNamespace(index=index, id=call_id, function=SimpleNamespace(name=name, arguments=arguments))
    return SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=None, tool_calls=[call]))])


class FakeLLM:
    """Scripted stand-in for AsyncOpenAI.

    Streaming create() pops one round of chunks; non-streaming create()
    (memory summaries) pops one scripted summary text.
    """

    def __init__(
        self,
        rounds: list[list[SimpleNamespace]],
        summaries: list[str] | None = None,
        transcriptions: list[str] | None = None,
    ) -> None:
        self.rounds = list(rounds)
        self.summaries = list(summaries or [])
        self.transcriptions = list(transcriptions or [])
        self.calls: list[dict] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))
        self.audio = SimpleNamespace(transcriptions=SimpleNamespace(create=self._transcribe))

    async def _transcribe(self, **kwargs):
        self.calls.append(kwargs)
        if not self.transcriptions:
            raise RuntimeError("FakeLLM: transcription not scripted")
        return SimpleNamespace(text=self.transcriptions.pop(0))

    async def _create(self, **kwargs):
        self.calls.append(kwargs)
        if not kwargs.get("stream"):
            if not self.summaries:
                raise RuntimeError("FakeLLM: summary not scripted")
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self.summaries.pop(0)))])
        if not self.rounds:
            raise RuntimeError("FakeLLM: rounds exhausted")
        chunks = self.rounds.pop(0)

        async def stream() -> AsyncIterator[SimpleNamespace]:
            for chunk in chunks:
                yield chunk

        return stream()

    async def close(self) -> None:
        pass


@asynccontextmanager
async def chat_client(
    tmp_path: Path, llm: FakeLLM | None = None, **settings_overrides
) -> AsyncIterator[tuple[httpx.AsyncClient, FastAPI]]:
    application = create_app(
        Settings(
            _env_file=None,
            bot_token=BOT_TOKEN,
            data_dir=str(tmp_path),
            static_dir=str(tmp_path / "no-static"),
            **settings_overrides,
        )
    )
    async with application.router.lifespan_context(application):
        application.state.llm = llm
        transport = httpx.ASGITransport(app=application)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as transport_client:
            yield transport_client, application


def sse_events(body: str) -> list[dict]:
    return [json.loads(line[len("data: ") :]) for line in body.splitlines() if line.startswith("data: ")]


async def create_character(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/api/character", json={"name": "Лягуш", "archetype": "warrior", "backstory": "Из болота."}, headers=AUTH
    )
    assert response.status_code == 201


async def test_turn_503_without_llm(tmp_path: Path) -> None:
    async with chat_client(tmp_path) as (client, _app):
        assert (await client.post("/api/game/turn", json={"text": "привет"}, headers=AUTH)).status_code == 503


async def test_turn_404_without_character(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([])) as (client, _app):
        assert (await client.post("/api/game/turn", json={"text": "привет"}, headers=AUTH)).status_code == 404


async def test_intro_turn_with_tools(tmp_path: Path) -> None:
    llm = FakeLLM(
        [
            [
                tool_chunk(0, "c1", "apply_damage", '{"amount": 3, "reason": "ловушка"}'),
                tool_chunk(1, "c2", "add_item", '{"item": "Ржавый ключ"}'),
                tool_chunk(
                    2, "c3", "update_world_fact", '{"key": "npc_страж", "fact": "Страж у ворот должен игроку услугу."}'
                ),
            ],
            [text_chunk("Ты находишь "), text_chunk("ржавый ключ.")],
            [text_chunk("Ворота скрипят.")],
        ]
    )
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_character(client)
        response = await client.post("/api/game/turn", json={"text": ""}, headers=AUTH)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        events = sse_events(response.text)

        cards = [e["card"] for e in events if e["type"] == "card"]
        assert [c["kind"] for c in cards] == ["hp", "item", "fact"]
        assert cards[0]["hp"] == 9 and cards[0]["delta"] == -3
        text = "".join(e["text"] for e in events if e["type"] == "delta")
        assert text == "Ты находишь ржавый ключ."
        done = events[-1]
        assert done["type"] == "done"
        assert done["character"]["hp"] == 9
        assert "Ржавый ключ" in done["character"]["inventory"]

        assert len(llm.calls) == 2
        tool_messages = [m for m in llm.calls[1]["messages"] if m["role"] == "tool"]
        assert len(tool_messages) == 3

        history = (await client.get("/api/game/history", headers=AUTH)).json()
        assert [m["role"] for m in history["messages"]] == ["user", "assistant"]
        assert history["messages"][0]["content"] == "(начало приключения)"
        assert history["messages"][1]["cards"] == cards

        second = await client.post("/api/game/turn", json={"text": "Иду к воротам"}, headers=AUTH)
        assert second.status_code == 200
        assert "npc_страж" in llm.calls[2]["messages"][0]["content"]
        assert "Журнал механики" in llm.calls[2]["messages"][0]["content"]
        assert "механика" not in llm.calls[2]["messages"][-2]["content"]


async def test_second_turn_uses_history_and_env_model(tmp_path: Path) -> None:
    llm = FakeLLM([[text_chunk("Пролог.")], [text_chunk("Продолжение.")]])
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_character(client)
        await client.post("/api/game/turn", json={"text": ""}, headers=AUTH)

        await client.post("/api/game/turn", json={"text": "Осматриваюсь"}, headers=AUTH)
        assert llm.calls[-1]["model"] == "qwen/qwen3.8-flash"
        contents = [m["content"] for m in llm.calls[-1]["messages"]]
        assert "Пролог." in contents and "Осматриваюсь" in contents

        empty = await client.post("/api/game/turn", json={"text": "  "}, headers=AUTH)
        assert empty.status_code == 422


async def test_llm_error_keeps_user_message(tmp_path: Path) -> None:
    llm = FakeLLM([])
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_character(client)
        response = await client.post("/api/game/turn", json={"text": "привет"}, headers=AUTH)
        events = sse_events(response.text)
        assert events[-1]["type"] == "error"
        history = (await client.get("/api/game/history", headers=AUTH)).json()
        assert [m["role"] for m in history["messages"]] == ["user"]


async def test_history_empty_without_campaign(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([])) as (client, _app):
        history = (await client.get("/api/game/history", headers=AUTH)).json()
        assert history == {"messages": []}


def test_system_prompt_language_and_fairness() -> None:
    prompt = build_system_prompt({"difficulty": "normal"}, [])
    assert "Украинский" in prompt
    assert "НЕ подыгрывай" in prompt
    assert "этого нет" in prompt
    assert "ЗАПРЕЩЕНЫ числа бросков" in prompt
    assert "ОБЯЗАТЕЛЬНО вызови roll_check" in prompt
    assert "НЕ предлагай варианты действий" in prompt
    assert "НИКОГДА не выводи его" in prompt
    assert "Что ты будешь делать?" in prompt
    assert "не создаёт меч" in prompt
    assert "Непрерывность — не путай факты" in prompt
    assert "не приписывай предмету чужие свойства" in prompt
    assert "*call_tool*" in prompt
    assert prompt.rstrip().endswith("без *call_tool* и имён инструментов.")


def test_stream_sanitizer_holds_partial_markers() -> None:
    san = StreamSanitizer()
    assert san.feed("Страж хмурится. *call_") == "Страж хмурится. "
    assert san.feed("tool* Он молчит.") == ""
    assert san.flush() == " Он молчит."

    san = StreamSanitizer()
    assert san.feed("Дверь скрипит.\n[механика: проверка") == "Дверь скрипит.\n"
    assert san.feed(" внимательности: d20=12 — успех]") == ""
    assert san.flush() == ""

    san = StreamSanitizer()
    assert san.feed("Обрыв на полуслове [механика: проверка") == "Обрыв на полуслове "
    assert san.flush() == ""


async def test_mechanics_annotation_stripped_from_reply(tmp_path: Path) -> None:
    llm = FakeLLM([[text_chunk("Дверь скрипит.\n[механика: проверка внимательности: d20=12+1=13 vs DC 10 — успех]")]])
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_character(client)
        await client.post("/api/game/turn", json={"text": "Осматриваюсь"}, headers=AUTH)
        history = (await client.get("/api/game/history", headers=AUTH)).json()
        assert history["messages"][-1]["content"] == "Дверь скрипит."


async def test_call_tool_marker_stripped_from_stream_and_reply(tmp_path: Path) -> None:
    llm = FakeLLM([[text_chunk("Страж хмурится. *call_"), text_chunk("tool* Он молчит.")]])
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_character(client)
        response = await client.post("/api/game/turn", json={"text": "Осматриваюсь"}, headers=AUTH)
        events = sse_events(response.text)
        streamed = "".join(e["text"] for e in events if e["type"] == "delta")
        assert "call_tool" not in streamed
        assert "Страж хмурится." in streamed and "Он молчит." in streamed
        history = (await client.get("/api/game/history", headers=AUTH)).json()
        assert "call_tool" not in history["messages"][-1]["content"]

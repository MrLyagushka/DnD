"""Квесты, бестиарий и лут, голоса NPC, уход игрока из группы, порядок характеристик."""

import random
from pathlib import Path

from sqlalchemy import select

from app.db.models import Campaign, CampaignMember, Character, Combat, Message, User, WorldFact
from app.game import srd
from app.game.combat import validate_enemies
from app.game.party import leave_party, return_to_party
from app.game.rules import ABILITIES, new_character
from app.llm.sanitize import StreamSanitizer, strip_mechanics
from app.voice import yandex
from app.voice.speakers import extract_speech, restore_markers, split_segments
from tests.test_chat import AUTH, FakeLLM, chat_client, create_character, sse_events, text_chunk
from tests.test_combat import tool_call


async def test_quest_journal_statuses_and_archive(tmp_path: Path) -> None:
    def fact(key: str, text: str, status: str | None = None, index: int = 0):
        args = {"key": key, "fact": text} | ({"status": status} if status else {})
        return tool_call("update_world_fact", args, index=index)

    llm = FakeLLM(
        [
            [fact("цель_этапа", "Найти кузнеца"), fact("npc_страж", "Страж ворчлив", index=1)],
            [text_chunk("Ок.")],
            [fact("цель_этапа", "Найти кузнеца", "done")],
            [fact("цель_этапа", "Вернуть молот")],
            [text_chunk("Ок.")],
        ]
    )
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_character(client)
        await client.post("/api/game/turn", json={"text": "Привет"}, headers=AUTH)
        first = (await client.get("/api/game/quests", headers=AUTH)).json()["quests"]
        assert [(q["title"], q["status"]) for q in first] == [("Цель этапа", "active")]

        await client.post("/api/game/turn", json={"text": "Нашёл"}, headers=AUTH)
        quests = (await client.get("/api/game/quests", headers=AUTH)).json()["quests"]
        assert {(q["fact"], q["status"]) for q in quests} == {("Найти кузнеца", "done"), ("Вернуть молот", "active")}


async def test_npc_speaker_is_hidden_and_stored(tmp_path: Path) -> None:
    llm = FakeLLM([[text_chunk("Страж хмурится. [[Бо"), text_chunk("рин|м]]«Стой!» Он ждёт.")]])
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_character(client)
        events = sse_events((await client.post("/api/game/turn", json={"text": "Иду"}, headers=AUTH)).text)
        streamed = "".join(e["text"] for e in events if e["type"] == "delta")
        assert streamed == "Страж хмурится. «Стой!» Он ждёт."
        assert events[-1]["speakers"] == ["Борин"]
        history = (await client.get("/api/game/history", headers=AUTH)).json()["messages"]
        assert history[-1]["content"] == streamed and history[-1]["speakers"] == ["Борин"]


def test_speech_segments_and_markers() -> None:
    raw = "Страж хмурится. [[Борин|м]]«Стой!» Дочь шепчет: [[Лия|ж]]«Беги»."
    text = strip_mechanics(raw)
    speech = extract_speech(raw)
    assert restore_markers(text, speech).count("[[") == 2
    for part, voice in zip(speech, ("zahar", "jane"), strict=True):
        part["voice"] = voice
    assert split_segments(text, speech, "alena") == [
        ("Страж хмурится.", "alena"),
        ("Стой!", "zahar"),
        ("Дочь шепчет:", "alena"),
        ("Беги", "jane"),
    ]
    san = StreamSanitizer()
    assert san.feed("Да. [[Лия|ж]]") == "Да. "


def test_monster_statblock_overrides_model_numbers() -> None:
    enemies = validate_enemies([{"monster": "гоблин", "hp": 1}, {"monster": "Гоблин"}], "Герой")
    assert [(e["name"], e["hp"], e["ac"]) for e in enemies] == [("Гоблин", 7, 15), ("Гоблин 2", 7, 15)]
    assert srd.find_monster("Ghoul") == "ghoul" and srd.find_monster("дракон-жвачка") is None


def test_loot_is_capped_by_hero_level_and_coins_are_spent_with_change() -> None:
    loot = srd.roll_loot("hoard", cr=20, level=1, rng=random.Random(1))
    assert loot["coins"]["gp"] <= 100
    bag = srd.add_coins(["Меч"], {"gp": 2, "sp": 5})
    assert bag == ["Меч", "Монеты: 2 зм, 5 см"]
    assert srd.spend_coins(bag, {"sp": 7}) == ["Меч", "Монеты: 1 зм, 8 см"]


async def test_leaving_player_is_taken_by_the_hand(tmp_path: Path) -> None:
    llm = FakeLLM([])
    async with chat_client(tmp_path, llm) as (client, app):
        await create_character(client)
        async with app.state.sessionmaker() as session:
            campaign = (await session.execute(select(Campaign))).scalar_one()
            guest = User(tg_id=999)
            session.add(guest)
            await session.flush()
            session.add(CampaignMember(campaign_id=campaign.id, user_id=guest.id))
            hero = Character(campaign_id=campaign.id, user_id=guest.id, **new_character("Гимли", "warrior"))
            session.add(hero)
            session.add(Message(campaign_id=campaign.id, role="assistant", content="Начало.", cards=[]))
            await session.flush()
            session.add(
                Combat(
                    campaign_id=campaign.id,
                    state={"enemies": [], "party": ["Гимли"], "order": ["Гимли"], "out": []},
                    snapshot={},
                )
            )
            await session.commit()

            await leave_party(session, guest.id, campaign)
            last = (await session.execute(select(Message).order_by(Message.id.desc()).limit(1))).scalar_one()
            assert last.content == "Появляется костлявая рука и забирает Гимли. Все в шоке."
            assert (await session.execute(select(Combat))).scalar_one().state["order"] == []

            session.add(CampaignMember(campaign_id=campaign.id, user_id=guest.id))
            await return_to_party(session, guest.id, campaign)
            await session.commit()
            assert (await session.execute(select(WorldFact))).scalars().all() == []


async def test_sheet_abilities_are_in_canonical_order(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([])) as (client, _app):
        stats = {"charisma": 8, "strength": 15, "wisdom": 12, "dexterity": 13, "intelligence": 10, "constitution": 14}
        body = {"name": "Торин", "archetype": "warrior", "system": "5e", "stats": stats}
        sheet = (await client.post("/api/character", json=body, headers=AUTH)).json()
        assert list(sheet["stats"]) == list(ABILITIES) == list(sheet["saves"])
        assert sheet["skills"][0]["key"] == "athletics"


async def test_tts_uses_npc_voice_and_caches_by_text_and_voice(tmp_path: Path, monkeypatch) -> None:
    calls: list[tuple[str, str]] = []

    async def fake_audio(text: str, voice: str, speed: float, api_key: str) -> bytes:
        calls.append((text, voice))
        return f"<{voice}>".encode()

    monkeypatch.setattr(yandex, "_request_audio", fake_audio)
    llm = FakeLLM([[text_chunk("Страж хмурится. [[Борин|м]]«Стой!»")]])
    async with chat_client(tmp_path, llm) as (client, app):
        app.state.settings.yandex_tts_api_key = "k"
        await create_character(client)
        done = sse_events((await client.post("/api/game/turn", json={"text": "Иду"}, headers=AUTH)).text)[-1]
        body = {"text": "Страж хмурится. «Стой!»", "message_id": done["message_id"]}
        first = await client.post("/api/voice/tts", json=body, headers=AUTH)
        again = await client.post("/api/voice/tts", json=body, headers=AUTH)
        assert first.content == again.content == b"<alena><filipp>"
        assert calls == [("Страж хмурится.", "alena"), ("Стой!", "filipp")]

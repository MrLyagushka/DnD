"""5e games end-to-end: creation, skill checks, spells, rests, XP/ASI, demo isolation."""

from pathlib import Path

from sqlalchemy import select

from app.db.models import Character5e
from app.llm import tools
from tests.test_chat import AUTH, FakeLLM, chat_client, sse_events, text_chunk
from tests.test_combat import fixed_check, fixed_dice, tool_call


async def create_5e(client, archetype: str = "warrior", **extra) -> dict:
    response = await client.post(
        "/api/character",
        json={"name": "Лягуш", "archetype": archetype, "backstory": "Из болота.", "system": "5e", **extra},
        headers=AUTH,
    )
    assert response.status_code == 201
    return response.json()


async def test_create_5e_sheet(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([])) as (client, _app):
        sheet = await create_5e(client, "mage")
        assert sheet["system"] == "5e"
        assert sheet["class_name"] == "Волшебник"
        assert sheet["hp"] == 6 and sheet["max_hp"] == 6
        assert sheet["proficiency_bonus"] == 2
        assert sheet["xp_to_next"] == 300
        assert sheet["casting_ability"] == "intelligence"
        assert len(sheet["skills"]) == 18
        proficient = {s["key"] for s in sheet["skills"] if s["proficient"]}
        assert proficient == {"arcana", "history"}
        assert sheet["spell_slots"] == {"1": {"max": 2, "used": 0}}
        assert sheet["hit_dice"] == {"die": 6, "total": 1, "spent": 0}
        assert sheet["pending_asi"] == 0
        assert sheet["saves_proficient"] == ["intelligence", "wisdom"]


async def test_demo_default_unchanged(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([])) as (client, _app):
        response = await client.post(
            "/api/character", json={"name": "Лягуш", "archetype": "warrior", "backstory": ""}, headers=AUTH
        )
        sheet = response.json()
        assert sheet["system"] == "demo"
        assert "skills" not in sheet
        assert sheet["xp_to_next"] == 100


async def test_skill_check_proficiency_and_prompt(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(tools, "roll_check", fixed_check(success=True))
    llm = FakeLLM(
        [
            [
                tool_call("skill_check", {"skill": "athletics", "dc": 12}),
                tool_call("skill_check", {"skill": "stealth", "dc": 12}, index=1),
            ],
            [text_chunk("Ты взбираешься на стену.")],
        ]
    )
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_5e(client, skills=["athletics", "intimidation"])
        response = await client.post("/api/game/turn", json={"text": "лезу на стену"}, headers=AUTH)
        events = sse_events(response.text)
        cards = [e["card"] for e in events if e["type"] == "card"]
        assert cards[0]["kind"] == "skill_check"
        assert cards[0]["skill_name"] == "Атлетика"
        assert cards[0]["proficient"] is True
        assert cards[0]["modifier"] == 5  # сила +3 и мастерство +2
        assert cards[1]["proficient"] is False
        assert cards[1]["modifier"] == 1  # ловкость +1, без владения
        prompt = llm.calls[0]["messages"][0]["content"]
        assert "Механика (DnD 5e, ядро)" in prompt
        assert "Навыки 5e (ключ=название)" in prompt
        tool_names = {t["function"]["name"] for t in llm.calls[0]["tools"]}
        assert "skill_check" in tool_names and "roll_check" not in tool_names


async def test_saving_throw(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(tools, "roll_check", fixed_check(success=True))
    llm = FakeLLM([[tool_call("saving_throw", {"ability": "strength", "dc": 12})], [text_chunk("Ты выстоял.")]])
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_5e(client)
        response = await client.post("/api/game/turn", json={"text": "держусь"}, headers=AUTH)
        cards = [e["card"] for e in sse_events(response.text) if e["type"] == "card"]
        assert cards[0]["kind"] == "save"
        assert cards[0]["proficient"] is True
        assert cards[0]["modifier"] == 5


async def test_cast_spell_slots_cantrip_and_exhaustion(tmp_path: Path) -> None:
    llm = FakeLLM(
        [
            [
                tool_call("cast_spell", {"name": "Волшебная стрела", "level": 1}),
                tool_call("cast_spell", {"name": "Щит", "level": 1}, index=1),
                tool_call("cast_spell", {"name": "Волшебная стрела", "level": 1}, index=2),
                tool_call("cast_spell", {"name": "Огненный снаряд", "level": 0}, index=3),
            ],
            [text_chunk("Магия иссякла.")],
        ]
    )
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_5e(client, "mage")
        response = await client.post(
            "/api/game/turn", json={"text": "кастую волшебную стрелу, щит и огненный снаряд"}, headers=AUTH
        )
        cards = [e["card"] for e in sse_events(response.text) if e["type"] == "card"]
        spells = [c for c in cards if c["kind"] == "spell"]
        assert len(spells) == 3  # третья ячейка исчерпана — карточки нет
        assert spells[0]["slots_left"] == 1
        assert spells[1]["slots_left"] == 0
        assert spells[2]["cantrip"] is True
        sheet = (await client.get("/api/character", headers=AUTH)).json()
        assert sheet["spell_slots"]["1"]["used"] == 2


async def test_cast_unknown_spell_rejected(tmp_path: Path) -> None:
    llm = FakeLLM(
        [
            [
                tool_call("cast_spell", {"name": "Метеоритный дождь", "level": 1}),
                tool_call("cast_spell", {"name": "Огненный снаряд", "level": 1}, index=1),
            ],
            [text_chunk("Магия не слушается.")],
        ]
    )
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_5e(client, "mage")
        response = await client.post("/api/game/turn", json={"text": "кастую"}, headers=AUTH)
        assert not [e for e in sse_events(response.text) if e["type"] == "card"]
        sheet = (await client.get("/api/character", headers=AUTH)).json()
        assert sheet["spell_slots"]["1"]["used"] == 0
        assert {s["key"] for s in sheet["spells"]} == {"fire_bolt", "ray_of_frost", "magic_missile", "shield"}
        prompt = llm.calls[0]["messages"][0]["content"]
        assert "Заклинания игрока" in prompt
        assert "Волшебная стрела (круг 1)" in prompt


async def test_warlock_pact_slots_and_short_rest(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(tools, "roll_dice", fixed_dice(3))
    llm = FakeLLM(
        [
            [
                tool_call("cast_spell", {"name": "Сглаз", "level": 1}),
                tool_call("cast_spell", {"name": "Мистический заряд", "level": 0}, index=1),
                tool_call("short_rest", {"hit_dice": 0}, index=2),
                tool_call("cast_spell", {"name": "Сглаз", "level": 1}, index=3),
            ],
            [text_chunk("Покровитель доволен.")],
        ]
    )
    async with chat_client(tmp_path, llm) as (client, _app):
        sheet = await create_5e(client, "warlock", spells=["eldritch_blast", "mage_hand", "hex", "witch_bolt"])
        assert sheet["class_name"] == "Колдун"
        assert sheet["spell_slots"] == {"1": {"max": 1, "used": 0}}
        response = await client.post(
            "/api/game/turn", json={"text": "колдую сглаз и мистический заряд, отдыхаю"}, headers=AUTH
        )
        cards = [e["card"] for e in sse_events(response.text) if e["type"] == "card"]
        spells = [c for c in cards if c["kind"] == "spell"]
        assert len(spells) == 3  # после короткого отдыха ячейка договора восстановилась
        assert spells[0]["slots_left"] == 0
        assert spells[1]["cantrip"] is True
        assert spells[2]["slots_left"] == 0
        sheet = (await client.get("/api/character", headers=AUTH)).json()
        assert sheet["spell_slots"]["1"]["used"] == 1


async def test_rests_restore_hp_and_dice(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(tools, "roll_dice", fixed_dice(3))
    llm = FakeLLM(
        [
            [
                tool_call("apply_damage", {"amount": 8, "reason": "падение"}),
                tool_call("short_rest", {"hit_dice": 1}, index=1),
            ],
            [tool_call("long_rest", {})],
            [text_chunk("Ты отдохнул.")],
        ]
    )
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_5e(client)
        response = await client.post("/api/game/turn", json={"text": "отдыхаю"}, headers=AUTH)
        cards = [e["card"] for e in sse_events(response.text) if e["type"] == "card"]
        rests = [c for c in cards if c["kind"] == "rest"]
        assert rests[0]["rest"] == "short"
        assert rests[0]["healed"] == 5  # 1d10=3 + телосложение +2
        assert rests[0]["hp"] == 9  # 12 - 8 + 5
        assert rests[0]["hit_dice_left"] == 0
        assert rests[1]["rest"] == "long"
        assert rests[1]["hp"] == 12
        assert rests[1]["hit_dice_left"] == 1
        sheet = (await client.get("/api/character", headers=AUTH)).json()
        assert sheet["hit_dice"]["spent"] == 0


async def test_award_xp_5e_then_asi(tmp_path: Path) -> None:
    # лимит award_xp — 1000 за вызов, поэтому 2700 XP тремя наградами
    llm = FakeLLM(
        [
            [
                tool_call("award_xp", {"amount": 1000, "reason": "квест"}),
                tool_call("award_xp", {"amount": 1000, "reason": "квест"}, index=1),
                tool_call("award_xp", {"amount": 700, "reason": "квест"}, index=2),
            ],
            [text_chunk("Ты стал сильнее.")],
        ]
    )
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_5e(client)
        response = await client.post("/api/game/turn", json={"text": "завершаю квест"}, headers=AUTH)
        events = sse_events(response.text)
        assert events[-1]["type"] != "error", events[-1]
        cards = [e["card"] for e in events if e["type"] == "card"]
        assert len(cards) == 3 and all(c["kind"] == "xp" for c in cards)
        assert cards[-1]["level"] == 4
        assert cards[-1]["pending_asi"] == 1
        assert cards[-1]["max_hp"] == 36
        sheet_before = (await client.get("/api/character", headers=AUTH)).json()
        assert sheet_before["pending_asi"] == 1, sheet_before
        asi_response = await client.post("/api/character/asi", json={"ability": "strength"}, headers=AUTH)
        assert asi_response.status_code == 200, asi_response.text
        sheet = asi_response.json()
        assert sheet["stats"]["strength"] == 18
        assert sheet["pending_asi"] == 0
        assert (await client.post("/api/character/asi", json={"ability": "strength"}, headers=AUTH)).status_code == 409


async def test_asi_constitution_raises_max_hp(tmp_path: Path) -> None:
    llm = FakeLLM(
        [
            [
                tool_call("award_xp", {"amount": 1000, "reason": "квест"}),
                tool_call("award_xp", {"amount": 1000, "reason": "квест"}, index=1),
                tool_call("award_xp", {"amount": 700, "reason": "квест"}, index=2),
            ],
            [text_chunk("Ты стал сильнее.")],
        ]
    )
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_5e(client)
        await client.post("/api/game/turn", json={"text": "завершаю квест"}, headers=AUTH)
        before = (await client.get("/api/character", headers=AUTH)).json()
        sheet = (await client.post("/api/character/asi", json={"ability": "constitution"}, headers=AUTH)).json()
        gain = (sheet["modifiers"]["constitution"] - before["modifiers"]["constitution"]) * sheet["level"]
        assert gain > 0
        assert sheet["max_hp"] == before["max_hp"] + gain
        assert sheet["hp"] == before["hp"] + gain


async def test_asi_rejected_for_demo(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([])) as (client, _app):
        await client.post(
            "/api/character", json={"name": "Лягуш", "archetype": "warrior", "backstory": ""}, headers=AUTH
        )
        assert (await client.post("/api/character/asi", json={"ability": "strength"}, headers=AUTH)).status_code == 404


async def test_roll_check_rejected_in_5e(tmp_path: Path) -> None:
    llm = FakeLLM([[tool_call("roll_check", {"ability": "strength", "dc": 10})], [text_chunk("Эхо.")]])
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_5e(client)
        response = await client.post("/api/game/turn", json={"text": "проверка"}, headers=AUTH)
        assert not [e for e in sse_events(response.text) if e["type"] == "card"]


async def test_delete_slot_cleans_5e_state(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([])) as (client, app):
        await create_5e(client)
        slots = (await client.get("/api/slots", headers=AUTH)).json()["slots"]
        assert (await client.delete(f"/api/slots/{slots[0]['id']}", headers=AUTH)).status_code == 200
        async with app.state.sessionmaker() as session:
            rows = (await session.execute(select(Character5e))).scalars().all()
        assert rows == []


def _kept_19_check():
    from app.game.dice import CheckResult

    def check(**kwargs):
        kept = 19
        critical = kept >= kwargs.get("crit_min", 20)
        return CheckResult(
            ability=kwargs["ability"],
            rolls=[kept],
            kept=kept,
            modifier=kwargs["modifier"],
            total=kept + kwargs["modifier"],
            dc=kwargs["dc"],
            success=critical or kept + kwargs["modifier"] >= kwargs["dc"],
            critical=critical,
            fumble=False,
        )

    return check


async def test_champion_crit_19_and_prompt(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(tools, "roll_check", _kept_19_check())
    monkeypatch.setattr(tools, "roll_dice", fixed_dice(4))
    enemy = {"name": "Гоблин", "hp": 20, "damage": "1d6", "ac": 12, "attack": 2}
    llm = FakeLLM(
        [
            [
                tool_call("award_xp", {"amount": 900, "reason": "квест"}),
                tool_call("start_combat", {"enemies": [enemy]}, index=1),
                tool_call("player_attack", {"target": "Гоблин", "damage": "1d8"}, index=2),
            ],
            [text_chunk("Критический удар!")],
        ]
    )
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_5e(client, "warrior", subclass="champion")
        response = await client.post("/api/game/turn", json={"text": "бью гоблина"}, headers=AUTH)
        cards = [e["card"] for e in sse_events(response.text) if e["type"] == "card"]
        attack = next(c for c in cards if c["kind"] == "attack")
        assert attack["kept"] == 19
        assert attack["critical"] is True  # чемпион критует на 19–20 с 3 уровня
        assert attack["damage"] == 8  # 1d8=4, удвоено критом
        prompt = llm.calls[0]["messages"][0]["content"]
        assert "Подкласс: Чемпион" in prompt
        sheet = (await client.get("/api/character", headers=AUTH)).json()
        assert [f["name"] for f in sheet["subclass"]["features"]] == ["Улучшенный крит"]


async def test_non_champion_19_is_not_crit(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(tools, "roll_check", _kept_19_check())
    monkeypatch.setattr(tools, "roll_dice", fixed_dice(4))
    enemy = {"name": "Гоблин", "hp": 20, "damage": "1d6", "ac": 12, "attack": 2}
    llm = FakeLLM(
        [
            [
                tool_call("award_xp", {"amount": 900, "reason": "квест"}),
                tool_call("start_combat", {"enemies": [enemy]}, index=1),
                tool_call("player_attack", {"target": "Гоблин", "damage": "1d8"}, index=2),
            ],
            [text_chunk("Обычный удар.")],
        ]
    )
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_5e(client, "warrior", subclass="battle_master")
        response = await client.post("/api/game/turn", json={"text": "бью гоблина"}, headers=AUTH)
        cards = [e["card"] for e in sse_events(response.text) if e["type"] == "card"]
        attack = next(c for c in cards if c["kind"] == "attack")
        assert attack["kept"] == 19
        assert attack["critical"] is False
        assert attack["damage"] == 4


async def test_drow_innate_cantrip_cast_and_traits_prompt(tmp_path: Path) -> None:
    llm = FakeLLM(
        [[tool_call("cast_spell", {"name": "Пляшущие огоньки", "level": 0})], [text_chunk("Огоньки пляшут.")]]
    )
    async with chat_client(tmp_path, llm) as (client, _app):
        sheet = await create_5e(client, "warrior", race="drow")
        assert sheet["spells"][0]["key"] == "dancing_lights"
        response = await client.post("/api/game/turn", json={"text": "пускаю огоньки"}, headers=AUTH)
        cards = [e["card"] for e in sse_events(response.text) if e["type"] == "card"]
        assert cards[0]["kind"] == "spell" and cards[0]["cantrip"] is True
        prompt = llm.calls[0]["messages"][0]["content"]
        assert "Расовые особенности" in prompt
        assert "Тёмное зрение 120 фт" in prompt


async def test_draconic_sorcerer_extra_hp(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([])) as (client, _app):
        sheet = await create_5e(client, "sorcerer", subclass="draconic")
        assert sheet["hp"] == 9  # d6 + телосложение 14 (+2) + 1 драконья стойкость
    async with chat_client(tmp_path / "wild", FakeLLM([])) as (client, _app):
        sheet = await create_5e(client, "sorcerer", subclass="wild")
        assert sheet["subclass"]["key"] == "wild"
        assert sheet["hp"] == 8

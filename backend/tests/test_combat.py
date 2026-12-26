"""Combat tools: start/attack/end, XP levels, death rollback."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.game.combat import award_xp, validate_enemies, xp_to_next
from app.game.dice import CheckResult, DiceRoll
from app.llm import tools
from app.llm.prompts import build_system_prompt
from app.llm.tools import cards_summary
from tests.test_chat import AUTH, FakeLLM, chat_client, create_character, sse_events, text_chunk, tool_chunk

ENEMY = {"name": "Гоблин", "hp": 5, "damage": "1d6", "ac": 12, "attack": 2}


def tool_call(name: str, args: dict, index: int = 0) -> SimpleNamespace:
    return tool_chunk(index, f"c{index}", name, json.dumps(args, ensure_ascii=False))


def fixed_dice(total: int):
    def roll(notation: str, rng=None) -> DiceRoll:
        return DiceRoll(notation=notation, rolls=[total], modifier=0, total=total)

    return roll


def fixed_check(success: bool, critical: bool = False, fumble: bool = False):
    def check(**kwargs) -> CheckResult:
        kept = 20 if critical else 1 if fumble else 10
        return CheckResult(
            ability=kwargs["ability"],
            rolls=[kept],
            kept=kept,
            modifier=kwargs["modifier"],
            total=kept + kwargs["modifier"],
            dc=kwargs["dc"],
            success=success,
            critical=critical,
            fumble=fumble,
        )

    return check


async def test_start_combat_feeds_prompt_and_rejects_double_start(tmp_path: Path) -> None:
    llm = FakeLLM(
        [
            [
                tool_call("start_combat", {"enemies": [ENEMY], "reason": "засада"}),
                tool_call("start_combat", {"enemies": [ENEMY]}, index=1),
            ],
            [text_chunk("Гоблин скалится.")],
            [text_chunk("Бой продолжается.")],
        ]
    )
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_character(client)
        response = await client.post("/api/game/turn", json={"text": "Иду в лес"}, headers=AUTH)
        events = sse_events(response.text)
        cards = [e["card"] for e in events if e["type"] == "card"]
        assert [c["kind"] for c in cards] == ["combat_start"]
        assert cards[0]["enemies"] == [{"name": "Гоблин", "hp": 5, "max_hp": 5}]
        assert set(cards[0]["order"]) == {"Лягуш", "Гоблин"}
        tool_messages = [m for m in llm.calls[1]["messages"] if m["role"] == "tool"]
        assert "бой уже идёт" in tool_messages[1]["content"]

        await client.post("/api/game/turn", json={"text": "Атакую"}, headers=AUTH)
        system = llm.calls[2]["messages"][0]["content"]
        assert "Идёт бой (JSON)" in system and "Гоблин" in system


async def test_player_attack_victory_ends_combat_and_awards_xp(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(tools, "roll_check", fixed_check(success=True))
    monkeypatch.setattr(tools, "roll_dice", fixed_dice(7))
    llm = FakeLLM(
        [
            [tool_call("start_combat", {"enemies": [ENEMY]})],
            [tool_call("player_attack", {"target": "Гоблин", "ability": "strength", "damage": "1d8+3"})],
            [tool_call("award_xp", {"amount": 100, "reason": "победа"})],
            [text_chunk("Гоблин повержен.")],
            [text_chunk("Тишина.")],
        ]
    )
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_character(client)
        response = await client.post("/api/game/turn", json={"text": "Атакую гоблина"}, headers=AUTH)
        events = sse_events(response.text)
        cards = [e["card"] for e in events if e["type"] == "card"]
        assert [c["kind"] for c in cards] == ["combat_start", "attack", "xp"]
        attack = cards[1]
        assert attack["hit"] and attack["damage"] == 7 and attack["target_hp"] == 0
        assert attack["defeated"] and attack["combat_over"]
        xp = cards[2]
        assert xp["level"] == 2 and xp["xp"] == 0 and xp["leveled_up"] and xp["max_hp"] == 15
        done = events[-1]
        assert done["character"]["level"] == 2 and done["character"]["xp_to_next"] == 200

        await client.post("/api/game/turn", json={"text": "Осматриваюсь"}, headers=AUTH)
        assert "Идёт бой (JSON)" not in llm.calls[4]["messages"][0]["content"]


async def test_player_attack_miss_keeps_enemy_hp(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(tools, "roll_check", fixed_check(success=False, fumble=True))
    llm = FakeLLM(
        [
            [tool_call("start_combat", {"enemies": [ENEMY]})],
            [tool_call("player_attack", {"target": "Гоблин", "damage": "1d8"})],
            [text_chunk("Клинок свистит мимо.")],
        ]
    )
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_character(client)
        response = await client.post("/api/game/turn", json={"text": "Атакую"}, headers=AUTH)
        cards = [e["card"] for e in sse_events(response.text) if e["type"] == "card"]
        attack = cards[1]
        assert not attack["hit"] and attack["damage"] is None
        assert attack["target_hp"] == 5 and not attack["combat_over"]


async def test_enemy_attack_death_rolls_back_to_snapshot(tmp_path: Path, monkeypatch) -> None:
    def dice(notation: str, rng=None) -> DiceRoll:
        total = 20 if notation == "1d20" else 50
        return DiceRoll(notation=notation, rolls=[total], modifier=0, total=total)

    monkeypatch.setattr(tools, "roll_dice", dice)
    llm = FakeLLM(
        [
            [
                tool_call("apply_damage", {"amount": 3, "reason": "ловушка"}),
                tool_call("start_combat", {"enemies": [ENEMY]}, index=1),
            ],
            [text_chunk("Гоблин нападает.")],
            [tool_call("enemy_attack", {"enemy": "Гоблин"})],
            [text_chunk("Тьма.")],
            [text_chunk("Очнулся.")],
        ]
    )
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_character(client)
        first = await client.post("/api/game/turn", json={"text": "Иду в лес"}, headers=AUTH)
        done = sse_events(first.text)[-1]
        assert done["character"]["hp"] == 9

        second = await client.post("/api/game/turn", json={"text": "Жду"}, headers=AUTH)
        events = sse_events(second.text)
        cards = [e["card"] for e in events if e["type"] == "card"]
        assert [c["kind"] for c in cards] == ["enemy_attack", "death"]
        assert cards[1]["hp"] == 9 and cards[0]["actor"] == "Гоблин"
        assert events[-1]["character"]["hp"] == 9
        tool_messages = [m for m in llm.calls[3]["messages"] if m["role"] == "tool"]
        assert "player_dead" in tool_messages[0]["content"] and "штраф" in tool_messages[0]["content"]

        await client.post("/api/game/turn", json={"text": "Осматриваюсь"}, headers=AUTH)
        assert "Идёт бой (JSON)" not in llm.calls[4]["messages"][0]["content"]


async def test_enemy_attack_miss_keeps_hp(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(tools, "roll_dice", fixed_dice(1))
    llm = FakeLLM(
        [
            [tool_call("start_combat", {"enemies": [ENEMY]})],
            [tool_call("enemy_attack", {"enemy": "Гоблин"})],
            [text_chunk("Гоблин мажет.")],
        ]
    )
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_character(client)
        response = await client.post("/api/game/turn", json={"text": "Жду"}, headers=AUTH)
        cards = [e["card"] for e in sse_events(response.text) if e["type"] == "card"]
        assert [c["kind"] for c in cards] == ["combat_start", "enemy_attack"]
        assert not cards[1]["hit"] and cards[1]["damage"] is None and cards[1]["hp"] == 12


async def test_end_combat_clears_state(tmp_path: Path) -> None:
    llm = FakeLLM(
        [
            [
                tool_call("start_combat", {"enemies": [ENEMY]}),
                tool_call("end_combat", {"reason": "побег"}, index=1),
            ],
            [text_chunk("Ты убегаешь.")],
            [text_chunk("Лес спокоен.")],
        ]
    )
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_character(client)
        response = await client.post("/api/game/turn", json={"text": "Бегу"}, headers=AUTH)
        cards = [e["card"] for e in sse_events(response.text) if e["type"] == "card"]
        assert [c["kind"] for c in cards] == ["combat_start", "combat_end"]
        assert cards[1]["reason"] == "побег"
        await client.post("/api/game/turn", json={"text": "Осматриваюсь"}, headers=AUTH)
        assert "Идёт бой (JSON)" not in llm.calls[2]["messages"][0]["content"]


def test_combat_rules_in_prompt() -> None:
    combat = {"enemies": [ENEMY], "order": ["Лягуш", "Гоблин"]}
    prompt = build_system_prompt({"difficulty": "normal"}, [], combat=combat)
    for tool_name in ("start_combat", "player_attack", "enemy_attack", "end_combat", "award_xp"):
        assert tool_name in prompt
    assert "Идёт бой (JSON)" in prompt and "Гоблин" in prompt
    assert "Вне боя, если HP игрока упал до 0" in prompt
    assert prompt.rstrip().endswith("без *call_tool* и имён инструментов.")


def test_xp_curve_and_multi_level() -> None:
    character = SimpleNamespace(hp=10, max_hp=12, level=1, xp=0)
    info = award_xp(character, 350)
    assert character.level == 3 and character.xp == 50 and character.max_hp == 18
    assert character.hp == 16
    assert info["leveled_up"] and info["xp_to_next"] == 300
    assert xp_to_next(4) == 400


def test_validate_enemies_rejects_bad_input() -> None:
    with pytest.raises(ValueError, match="от 1 до 6"):
        validate_enemies([], "Лягуш")
    with pytest.raises(ValueError, match="имя врага"):
        validate_enemies([ENEMY, ENEMY], "Лягуш")
    with pytest.raises(ValueError, match="имя врага"):
        validate_enemies([{**ENEMY, "name": "Лягуш"}], "Лягуш")
    with pytest.raises(ValueError, match="урон врага"):
        validate_enemies([{**ENEMY, "damage": "кубик"}], "Лягуш")
    with pytest.raises(ValueError, match="hp врага"):
        validate_enemies([{**ENEMY, "hp": 0}], "Лягуш")
    ok = validate_enemies([ENEMY], "Лягуш")
    assert ok[0]["max_hp"] == 5 and ok[0]["ac"] == 12


def test_cards_summary_combat_kinds() -> None:
    summary = cards_summary(
        [
            {"kind": "combat_start", "enemies": [{"name": "Гоблин", "hp": 5}], "order": [], "reason": ""},
            {
                "kind": "attack",
                "target": "Гоблин",
                "kept": 10,
                "modifier": 3,
                "total": 13,
                "ac": 12,
                "hit": True,
                "critical": False,
                "fumble": False,
                "damage": 7,
                "notation": "1d8+3",
                "target_hp": 0,
                "target_max_hp": 5,
                "defeated": True,
                "combat_over": True,
            },
            {
                "kind": "xp",
                "amount": 30,
                "reason": "",
                "xp": 30,
                "level": 1,
                "xp_to_next": 100,
                "leveled_up": False,
                "hp": 12,
                "max_hp": 12,
            },
        ]
    )
    assert "бой начался" in summary and "повержен" in summary and "+30 XP" in summary

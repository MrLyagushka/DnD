"""Боёвка, повторы текста, хардкор, учёт NPC и вмешательство мастера."""

from pathlib import Path

from app.game.combat import armor_class, roll_attack_damage
from app.game.dice import DiceRoll
from app.llm import tools
from app.llm.dedupe import Deduper
from tests.test_chat import AUTH, FakeLLM, chat_client, create_character, sse_events, text_chunk
from tests.test_combat import fixed_dice, tool_call

GOBLIN = {"name": "Гоблин", "hp": 7, "damage": "1d6", "ac": 12, "attack": 2}


def cards_of(response) -> list[dict]:
    return [e["card"] for e in sse_events(response.text) if e["type"] == "card"]


async def turn(client, text: str):
    return await client.post("/api/game/turn", json={"text": text}, headers=AUTH)


def test_dedupe_drops_repeated_sentences_across_chunks() -> None:
    d = Deduper()
    first = d.feed("Гоблин бросается на тебя. Нет. ") + d.flush()
    second = d.feed("Гоблин бро") + d.feed("сается на тебя. Нет. Он рычит.") + d.flush()
    assert first == "Гоблин бросается на тебя. Нет. "
    assert second == "Нет. Он рычит."


async def test_reply_is_not_repeated_after_journal_tool(tmp_path: Path) -> None:
    fact = tool_call("update_world_fact", {"key": "npc_страж", "fact": "Ворчит."})
    llm = FakeLLM([[text_chunk("Страж кивает тебе молча."), fact], [text_chunk("Страж кивает тебе молча.")]])
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_character(client)
        await turn(client, "Привет")
        history = (await client.get("/api/game/history", headers=AUTH)).json()["messages"]
        assert history[-1]["content"] == "Страж кивает тебе молча."
        assert len(llm.calls) == 1


async def test_miss_never_damages_and_extra_attacks_are_refused(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(tools, "roll_dice", fixed_dice(1))
    llm = FakeLLM(
        [
            [tool_call("start_combat", {"enemies": [GOBLIN]})],
            [
                tool_call("enemy_attack", {"enemy": "гоблин"}),
                tool_call("apply_damage", {"amount": 50}, index=1),
                tool_call("enemy_attack", {"enemy": "Гоблин"}, index=2),
            ],
            [text_chunk("Мимо.")],
        ]
    )
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_character(client)
        response = await turn(client, "Нападаю")
        assert [c["kind"] for c in cards_of(response)] == ["combat_start", "enemy_attack"]
        done = sse_events(response.text)[-1]["character"]
        assert done["hp"] == done["max_hp"]


def test_compound_damage_crit_and_armor() -> None:
    def four(notation: str) -> DiceRoll:
        modifier = int(notation.split("+")[1]) if "+" in notation else 0
        return DiceRoll(notation=notation, rolls=[4], modifier=modifier, total=4 + modifier)

    assert roll_attack_damage("1d8+3+1d6", False, four) == 11
    assert roll_attack_damage("1d8+3", True, four) == 11  # модификатор не удваивается

    class Hero:
        stats = {"dexterity": 12, "constitution": 14, "wisdom": 10}
        inventory = ["Меч", "Кольчуга", "Щит"]
        archetype = "warrior"

    assert armor_class(Hero()) == 18


async def test_hardcore_death_closes_the_world(tmp_path: Path) -> None:
    llm = FakeLLM([[tool_call("apply_damage", {"amount": 999, "reason": "пропасть"})], [text_chunk("Тьма.")]])
    async with chat_client(tmp_path, llm) as (client, _app):
        body = {"name": "Торин", "archetype": "warrior", "system": "5e", "hardcore": True}
        assert (await client.post("/api/character", json=body, headers=AUTH)).status_code == 201
        response = await turn(client, "Прыгаю")
        assert cards_of(response)[-1]["world_over"] is True
        assert sse_events(response.text)[-1]["character"]["dead"] is True
        assert (await turn(client, "Я жив?")).status_code == 409
        slot = (await client.get("/api/slots", headers=AUTH)).json()["slots"][0]
        assert slot["dead"] and (await client.delete(f"/api/slots/{slot['id']}", headers=AUTH)).status_code == 200


async def test_npc_stays_wounded_between_fights(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(tools, "roll_dice", fixed_dice(3))
    hit = tool_call(
        "player_attack", {"target": "Гоблин", "damage": "1d8", "ability": "strength", "advantage": True}, index=1
    )
    llm = FakeLLM(
        [
            [tool_call("start_combat", {"enemies": [GOBLIN | {"hp": 40, "ac": 6}]}), hit],
            [tool_call("end_combat", {})],
            [text_chunk("Он бежит.")],
        ]
    )
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_character(client)
        response = await turn(client, "Бью")
        attack = next(c for c in cards_of(response) if c["kind"] == "attack")
        npc = (await client.get("/api/game/npcs", headers=AUTH)).json()["npcs"][0]
        assert npc["name"] == "Гоблин" and npc["hp"] == attack["target_hp"] and npc["max_hp"] == 40
        assert "notes" not in npc


async def test_gm_override_needs_a_complaint(tmp_path: Path) -> None:
    hurt = tool_call("apply_damage", {"amount": 5})
    fix_args = {"reason": "урон после промаха", "hp": 99}
    fix = tool_call("gm_override", fix_args)
    second = tool_call("gm_override", fix_args, index=1)
    llm = FakeLLM([[hurt, second], [text_chunk("Ой.")], [fix], [text_chunk("Исправлено.")]])
    async with chat_client(tmp_path, llm) as (client, _app):
        await create_character(client)
        first = await turn(client, "Хочу больше здоровья")
        assert [c["kind"] for c in cards_of(first)] == ["hp"]
        second = await turn(client, "Это баг, по мне промахнулись!")
        assert [c["kind"] for c in cards_of(second)] == ["gm_fix"]
        hero = sse_events(second.text)[-1]["character"]
        assert hero["hp"] == hero["max_hp"]

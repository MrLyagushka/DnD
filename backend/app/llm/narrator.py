"""One game turn: prompt assembly, streaming LLM call, tool loop, persistence."""

import json
import logging
from collections.abc import AsyncIterator

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.game import character_sheet, world_flags
from app.db.models import Campaign, Character, Character5e, Combat, Message, WorldFact
from app.game import npcs
from app.game.party import party_characters, party_prompt, party_tool, party_tools
from app.game.turnguard import TurnGuard
from app.llm.dedupe import Deduper
from app.llm.guards import spell_requested
from app.llm.prompts import INTRO_INSTRUCTION, INTRO_TEXT, build_system_prompt
from app.llm.sanitize import StreamSanitizer, strip_mechanics
from app.llm.tools import (
    cards_summary,
    tool_call_message,
    tool_result_message,
)
from app.memory.summarizer import RAW_WINDOW, fit_prompt_budget, maintain_memory, memory_block
from app.voice.speakers import assign_voices, extract_speech, restore_markers

logger = logging.getLogger(__name__)

MAX_TOOL_ROUNDS = 6


async def _history_messages(session: AsyncSession, campaign_id: int) -> tuple[list[dict], list[str]]:
    """Last K messages as LLM messages plus a separate recap of their mechanics.

    The recap goes into the system prompt: inside assistant turns the model copied it to the player.
    """
    rows = (
        (
            await session.execute(
                select(Message).where(Message.campaign_id == campaign_id).order_by(Message.id.desc()).limit(RAW_WINDOW)
            )
        )
        .scalars()
        .all()
    )
    messages, recaps = [], []
    for row in reversed(rows):
        content = strip_mechanics(row.content)
        if row.role == "assistant" and row.cards:
            recaps.append(cards_summary(row.cards))
        if row.role == "assistant" and row.speech:
            content = restore_markers(content, row.speech)
        if row.role == "user" and row.author and content != INTRO_TEXT:
            content = f"{row.author}: {content}"
        messages.append({"role": row.role, "content": content})
    return messages, recaps[-5:]


def _accumulate_tool_call(acc: dict, delta) -> None:
    """Merge a streamed tool_call delta into the per-index accumulator."""
    if delta.id:
        acc["id"] = delta.id
    if delta.function:
        if delta.function.name:
            acc["name"] += delta.function.name
        if delta.function.arguments:
            acc["arguments"] += delta.function.arguments


async def run_turn(
    session: AsyncSession,
    campaign: Campaign,
    character: Character,
    user_text: str,
    llm,
    model: str,
    summary_model: str,
    narrator_voice: str = "",
) -> AsyncIterator[dict]:
    """Run one turn, yielding SSE events: card / delta / done.

    The user message is persisted before the LLM call so it survives errors;
    the assistant message (text + cards) is saved after the stream completes.
    Memory maintenance (scene summaries) runs after the done event.
    """
    facts = [
        {"key": f.key, "fact": f.fact, "status": f.status}
        for f in (await session.execute(select(WorldFact).where(WorldFact.campaign_id == campaign.id))).scalars()
    ]
    history, recaps = await _history_messages(session, campaign.id)
    last_reply = next((m["content"] for m in reversed(history) if m["role"] == "assistant"), "")
    is_intro = not history and user_text == INTRO_TEXT
    combat = (await session.execute(select(Combat).where(Combat.campaign_id == campaign.id))).scalar_one_or_none()
    row5e = None
    if campaign.system == "5e":
        row5e = (
            await session.execute(select(Character5e).where(Character5e.character_id == character.id))
        ).scalar_one_or_none()
    system = build_system_prompt(
        character_sheet(character, campaign.system, row5e.state if row5e else None),
        facts,
        await memory_block(session, campaign.id),
        combat.state if combat else None,
        system=campaign.system,
        story=campaign.story,
        dm_secret=campaign.dm_secret,
        hardcore=campaign.hardcore,
    )
    if npc_block := await npcs.prompt_block(session, campaign.id):
        system += "\n\n" + npc_block
    party = await party_characters(session, campaign)
    multiplayer = len(party) > 1
    if multiplayer:
        system += "\n\n" + await party_prompt(session, character, party)
    if recaps:
        system += "\n\nЖурнал механики прошлых ходов (служебный, уже применён кодом; в ответ не копируй):\n"
        system += "\n".join(f"- {r}" for r in recaps)
    user_content = INTRO_INSTRUCTION if is_intro else (f"{character.name}: {user_text}" if multiplayer else user_text)
    messages = fit_prompt_budget(
        [{"role": "system", "content": system}, *history, {"role": "user", "content": user_content}]
    )

    session.add(Message(campaign_id=campaign.id, role="user", content=user_text,
                        author=character.name if multiplayer else None))
    await session.commit()

    cards: list[dict] = []
    text_parts: list[str] = []
    raw_parts: list[str] = []  # ответ до чистки: в нём метки говорящих
    guard = TurnGuard(user_text)
    dedupe = Deduper()
    tool_names = {t["function"]["name"] for t in party_tools(campaign.system, multiplayer)}
    spell_cast = spell_refused = False
    for round_no in range(MAX_TOOL_ROUNDS + 1):
        kwargs: dict = {"model": model, "messages": messages, "stream": True}
        if round_no < MAX_TOOL_ROUNDS:
            kwargs["tools"] = party_tools(campaign.system, multiplayer)
        stream = await llm.chat.completions.create(**kwargs)
        sanitizer = StreamSanitizer(tool_names if round_no < MAX_TOOL_ROUNDS else None)
        round_text: list[str] = []
        calls: dict[int, dict] = {}
        async for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if delta is None:
                continue
            if delta.content:
                raw_parts.append(delta.content)
                piece = dedupe.feed(sanitizer.feed(delta.content))
                if piece:
                    round_text.append(piece)
                    yield {"type": "delta", "text": piece}
            for tc in delta.tool_calls or []:
                _accumulate_tool_call(calls.setdefault(tc.index, {"id": "", "name": "", "arguments": ""}), tc)
        tail = dedupe.feed(sanitizer.flush()) + dedupe.flush()
        if tail:
            round_text.append(tail)
            yield {"type": "delta", "text": tail}
        text = "".join(round_text)
        if text:
            text_parts.append(text)
        if not calls:
            # вызовы, написанные текстом вместо function-calling, тоже выполняем
            calls = {
                i: {"id": f"text_{round_no}_{i}", "name": name, "arguments": json.dumps(args, ensure_ascii=False)}
                for i, (name, args) in enumerate(sanitizer.calls)
            }
        if not calls:
            break
        ordered = [calls[i] for i in sorted(calls)]
        messages.append(tool_call_message(ordered, text))
        failed = False
        for call in ordered:
            name = call["name"]
            try:
                args = json.loads(call["arguments"] or "{}")
                if not isinstance(args, dict):
                    raise ValueError
            except ValueError:
                args = None
            magic_attack = (
                campaign.system == "5e"
                and name == "player_attack"
                and args is not None
                and args.get("ability") in ("intelligence", "wisdom", "charisma")
            )
            if args is None:
                result = {"error": "аргументы — не JSON-объект, повтори вызов"}
            elif name == "cast_spell" and not spell_requested(str(args.get("name", "")), user_text, last_reply):
                spell_refused = True
                result = {
                    "error": "игрок не называл это заклинание: не колдуй и не атакуй за него, "
                    "спроси, какое заклинание он применяет"
                }
            elif name == "player_attack" and (spell_refused or (magic_attack and not spell_cast)):
                result = {"error": "магическая атака — только после cast_spell по заявке игрока"}
            else:
                actor = next(
                    (c for c in party if c.name.casefold() == str(args.get("actor", "")).strip().casefold()), character
                )
                fight = (
                    await session.execute(select(Combat).where(Combat.campaign_id == campaign.id))
                ).scalar_one_or_none()
                if refusal := guard.check(name, args, actor, fight):
                    result, new_cards = {"error": refusal}, []
                else:
                    result, new_cards = await party_tool(name, args, character, campaign, session, party)
                    guard.record(name, args, result, actor)
                    spell_cast = spell_cast or (name == "cast_spell" and bool(new_cards))
                for card in new_cards:
                    cards.append(card)
                    yield {"type": "card", "card": card}
            failed = failed or "error" in result
            if text and call is ordered[-1]:
                result = result | {"уже_показано": "твой текст игрок уже видел: не повторяй его"}
            messages.append(tool_result_message(call["id"], result))
        # ответ уже дан, а вызовы были только учётные: ещё один раунд лишь повторил бы текст
        if text and not failed and all(c["name"] in ("update_world_fact", "set_npc") for c in ordered):
            break

    speech = await assign_voices(session, campaign.id, extract_speech("".join(raw_parts)), narrator_voice)
    for part in speech:
        await npcs.ensure(session, campaign.id, part["speaker"])
    assistant = Message(
        campaign_id=campaign.id,
        role="assistant",
        content=strip_mechanics("\n".join(text_parts)),
        cards=cards,
        speech=speech,
    )
    session.add(assistant)
    await session.commit()
    yield {
        "type": "done",
        "message_id": assistant.id,
        "speakers": list(dict.fromkeys(part["speaker"] for part in speech)),
        "character": world_flags(
            character_sheet(character, campaign.system, row5e.state if row5e else None), campaign
        ),
    }

    try:
        await maintain_memory(session, campaign.id, llm, summary_model)
    except Exception:
        logger.exception("memory maintenance failed")
        await session.rollback()

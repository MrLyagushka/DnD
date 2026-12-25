"""One game turn: prompt assembly, streaming LLM call, tool loop, persistence."""

import json
import logging
from collections.abc import AsyncIterator

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.game import character_sheet
from app.db.models import Campaign, Character, Character5e, Combat, Message, WorldFact
from app.llm.prompts import INTRO_INSTRUCTION, INTRO_TEXT, build_system_prompt
from app.llm.tools import (
    StreamSanitizer,
    cards_summary,
    execute_tool,
    strip_mechanics,
    tool_call_message,
    tool_result_message,
    tools_for,
)
from app.memory.summarizer import RAW_WINDOW, fit_prompt_budget, maintain_memory, memory_block

logger = logging.getLogger(__name__)

MAX_TOOL_ROUNDS = 6


async def _history_messages(session: AsyncSession, campaign_id: int) -> list[dict]:
    """Last K messages as LLM messages; mechanics cards become a recap line."""
    rows = (
        (
            await session.execute(
                select(Message).where(Message.campaign_id == campaign_id).order_by(Message.id.desc()).limit(RAW_WINDOW)
            )
        )
        .scalars()
        .all()
    )
    messages = []
    for row in reversed(rows):
        content = strip_mechanics(row.content)
        if row.role == "assistant" and row.cards:
            content += f"\n[механика: {cards_summary(row.cards)}]"
        messages.append({"role": row.role, "content": content})
    return messages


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
) -> AsyncIterator[dict]:
    """Run one turn, yielding SSE events: card / delta / done.

    The user message is persisted before the LLM call so it survives errors;
    the assistant message (text + cards) is saved after the stream completes.
    Memory maintenance (scene summaries) runs after the done event.
    """
    facts = [
        {"key": f.key, "fact": f.fact}
        for f in (await session.execute(select(WorldFact).where(WorldFact.campaign_id == campaign.id))).scalars()
    ]
    history = await _history_messages(session, campaign.id)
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
    )
    user_content = INTRO_INSTRUCTION if is_intro else user_text
    messages = fit_prompt_budget(
        [{"role": "system", "content": system}, *history, {"role": "user", "content": user_content}]
    )

    session.add(Message(campaign_id=campaign.id, role="user", content=user_text))
    await session.commit()

    cards: list[dict] = []
    text_parts: list[str] = []
    for round_no in range(MAX_TOOL_ROUNDS + 1):
        kwargs: dict = {"model": model, "messages": messages, "stream": True}
        if round_no < MAX_TOOL_ROUNDS:
            kwargs["tools"] = tools_for(campaign.system)
        stream = await llm.chat.completions.create(**kwargs)
        sanitizer = StreamSanitizer()
        round_text: list[str] = []
        calls: dict[int, dict] = {}
        async for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if delta is None:
                continue
            if delta.content:
                piece = sanitizer.feed(delta.content)
                if piece:
                    round_text.append(piece)
                    yield {"type": "delta", "text": piece}
            for tc in delta.tool_calls or []:
                _accumulate_tool_call(calls.setdefault(tc.index, {"id": "", "name": "", "arguments": ""}), tc)
        tail = sanitizer.flush()
        if tail:
            round_text.append(tail)
            yield {"type": "delta", "text": tail}
        text = "".join(round_text)
        if text:
            text_parts.append(text)
        if not calls:
            break
        ordered = [calls[i] for i in sorted(calls)]
        messages.append(tool_call_message(ordered, text))
        for call in ordered:
            try:
                args = json.loads(call["arguments"] or "{}")
            except json.JSONDecodeError:
                args = {}
            result, card = await execute_tool(call["name"], args, character, campaign, session)
            if card is not None:
                cards.append(card)
                yield {"type": "card", "card": card}
            messages.append(tool_result_message(call["id"], result))

    assistant = Message(
        campaign_id=campaign.id, role="assistant", content=strip_mechanics("\n".join(text_parts)), cards=cards
    )
    session.add(assistant)
    await session.commit()
    yield {
        "type": "done",
        "message_id": assistant.id,
        "character": character_sheet(character, campaign.system, row5e.state if row5e else None),
    }

    try:
        await maintain_memory(session, campaign.id, llm, summary_model)
    except Exception:
        logger.exception("memory maintenance failed")
        await session.rollback()

"""Long-campaign memory: scene summaries, arc compression and prompt budget guard.

Raw history is never deleted; summaries only compress what goes into the prompt.
"""

import logging

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Message, SceneSummary
from app.llm.prompts import ARC_SUMMARY_SYSTEM, SUMMARY_SYSTEM
from app.llm.sanitize import strip_mechanics
from app.llm.tools import cards_summary

logger = logging.getLogger(__name__)

RAW_WINDOW = 20
SCENE_CHUNK = 20
MAX_SCENES_BEFORE_ARC = 10
MAX_SUMMARY_CHARS = 1500
CATCH_UP_LIMIT = 3
PROMPT_CHAR_BUDGET = 24_000


def _transcript(rows: list[Message]) -> str:
    lines = []
    for row in rows:
        content = strip_mechanics(row.content)
        if row.role == "assistant" and row.cards:
            content += f"\n[механика: {cards_summary(row.cards)}]"
        lines.append(f"{row.role}: {content}")
    return "\n\n".join(lines)


async def _summarize(llm, model: str, system: str, text: str) -> str:
    response = await llm.chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": text}],
    )
    return (response.choices[0].message.content or "").strip()[:MAX_SUMMARY_CHARS]


async def memory_block(session: AsyncSession, campaign_id: int) -> str:
    """Prompt section: arc summaries first, then scenes not yet folded into an arc."""
    rows = (
        (
            await session.execute(
                select(SceneSummary).where(SceneSummary.campaign_id == campaign_id).order_by(SceneSummary.id)
            )
        )
        .scalars()
        .all()
    )
    arcs = [r for r in rows if r.level == 1]
    arc_covered = max((r.to_message_id for r in arcs), default=0)
    scenes = [r for r in rows if r.level == 0 and r.to_message_id > arc_covered]
    if not arcs and not scenes:
        return ""
    lines = ["Ранее в кампании (саммари — помни эти события):"]
    lines += [f"- {r.summary}" for r in arcs + scenes]
    return "\n".join(lines)


async def maintain_memory(session: AsyncSession, campaign_id: int, llm, model: str) -> None:
    """Summarize old message chunks (outside the raw window), then compress scenes into arcs."""
    for _ in range(CATCH_UP_LIMIT):
        covered = (
            await session.execute(
                select(func.max(SceneSummary.to_message_id)).where(
                    SceneSummary.campaign_id == campaign_id, SceneSummary.level == 0
                )
            )
        ).scalar() or 0
        recent = (
            select(Message.id)
            .where(Message.campaign_id == campaign_id)
            .order_by(Message.id.desc())
            .limit(RAW_WINDOW)
            .subquery()
        )
        rows = (
            (
                await session.execute(
                    select(Message)
                    .where(
                        Message.campaign_id == campaign_id, Message.id > covered, Message.id.not_in(select(recent.c.id))
                    )
                    .order_by(Message.id)
                    .limit(SCENE_CHUNK)
                )
            )
            .scalars()
            .all()
        )
        if len(rows) < SCENE_CHUNK:
            break
        summary = await _summarize(llm, model, SUMMARY_SYSTEM, _transcript(rows))
        if not summary:
            break
        session.add(
            SceneSummary(
                campaign_id=campaign_id,
                level=0,
                from_message_id=rows[0].id,
                to_message_id=rows[-1].id,
                summary=summary,
            )
        )
        await session.commit()
    await _compress_scenes(session, campaign_id, llm, model)


async def _compress_scenes(session: AsyncSession, campaign_id: int, llm, model: str) -> None:
    scenes = (
        (
            await session.execute(
                select(SceneSummary)
                .where(SceneSummary.campaign_id == campaign_id, SceneSummary.level == 0)
                .order_by(SceneSummary.id)
            )
        )
        .scalars()
        .all()
    )
    arc_covered = (
        await session.execute(
            select(func.max(SceneSummary.to_message_id)).where(
                SceneSummary.campaign_id == campaign_id, SceneSummary.level == 1
            )
        )
    ).scalar() or 0
    fresh = [r for r in scenes if r.to_message_id > arc_covered]
    if len(fresh) < MAX_SCENES_BEFORE_ARC:
        return
    batch = fresh[:MAX_SCENES_BEFORE_ARC]
    text = "\n\n".join(f"Сцена {i + 1}: {r.summary}" for i, r in enumerate(batch))
    summary = await _summarize(llm, model, ARC_SUMMARY_SYSTEM, text)
    if not summary:
        return
    session.add(
        SceneSummary(
            campaign_id=campaign_id,
            level=1,
            from_message_id=batch[0].from_message_id,
            to_message_id=batch[-1].to_message_id,
            summary=summary,
        )
    )
    await session.commit()


def fit_prompt_budget(messages: list[dict], budget: int = PROMPT_CHAR_BUDGET) -> list[dict]:
    """Token guard: drop oldest history first; system prompt and the last exchange stay."""
    while len(messages) > 3 and sum(len(m["content"]) for m in messages) > budget:
        messages.pop(1)
    return messages

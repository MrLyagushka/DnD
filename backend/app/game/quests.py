"""Журнал заданий: цели и квесты — это факты мира с особыми ключами и статусом."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import WorldFact

STATUSES = ("active", "progress", "done")
_MAIN = {"цель_кампании": ("campaign", "Цель кампании"), "цель_этапа": ("stage", "Цель этапа")}
ARCHIVE_MARK = "~"  # выполненная цель, чей ключ заняли следующей: «цель_этапа~2»


def _base(key: str) -> str:
    return key.split(ARCHIVE_MARK)[0].casefold()


def is_quest_key(key: str) -> bool:
    return _base(key) in _MAIN or _base(key).startswith("квест_")


def is_current_goal(fact: dict) -> bool:
    return (
        fact["key"].casefold().startswith("цель") and ARCHIVE_MARK not in fact["key"] and fact.get("status") != "done"
    )


async def save_quest(
    session: AsyncSession, campaign_id: int, existing: WorldFact | None, key: str, fact: str, status: str | None
) -> str:
    """Создать или обновить цель; вернуть итоговый статус.

    Без status прежний статус сохраняется. Если выполненную цель перезаписывают новой,
    старая уходит в архив и остаётся в журнале.
    """
    if status not in STATUSES:
        status = None
    if existing is None:
        session.add(WorldFact(campaign_id=campaign_id, key=key, fact=fact, status=status or "active"))
        return status or "active"
    if existing.status == "done" and existing.fact != fact and status != "done":
        keys = (await session.execute(select(WorldFact.key).where(WorldFact.campaign_id == campaign_id))).scalars()
        number = 1 + sum(k.startswith(key + ARCHIVE_MARK) for k in keys)
        session.add(
            WorldFact(
                campaign_id=campaign_id, key=f"{key[:58]}{ARCHIVE_MARK}{number}", fact=existing.fact, status="done"
            )
        )
        status = status or "active"
    existing.fact = fact
    existing.status = status or existing.status or "active"
    existing.updated_at = datetime.now(UTC).replace(tzinfo=None)
    return existing.status


def quest_view(row: WorldFact) -> dict:
    kind, title = _MAIN.get(_base(row.key), ("quest", ""))
    if not title:
        title = _base(row.key).removeprefix("квест_").replace("_", " ").strip().capitalize() or "Квест"
    return {"key": row.key, "kind": kind, "title": title, "fact": row.fact, "status": row.status or "active"}

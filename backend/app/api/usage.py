"""Admin-only usage statistics: monthly spend counters per user and donations total."""

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import func, select

from app.api.deps import SessionDep, UserDep
from app.db.models import Donation, UsageEvent, User

router = APIRouter(prefix="/api/usage", tags=["usage"])

KIND_FIELDS = {"turn": "turns", "tts_chars": "tts_chars", "stt": "stt"}


def _month_start() -> datetime:
    return datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0, tzinfo=None)


@router.get("")
async def usage(request: Request, user: UserDep, session: SessionDep) -> dict:
    settings = request.app.state.settings
    if not settings.admin_id or user.tg_id != settings.admin_id:
        raise HTTPException(status_code=403, detail="статистика доступна только админу")
    month = _month_start()
    totals = dict(
        (
            await session.execute(
                select(UsageEvent.kind, func.sum(UsageEvent.amount))
                .where(UsageEvent.created_at >= month)
                .group_by(UsageEvent.kind)
            )
        ).all()
    )
    per_user = (
        await session.execute(
            select(User.tg_id, User.username, UsageEvent.kind, func.sum(UsageEvent.amount))
            .join(UsageEvent, UsageEvent.user_id == User.id)
            .where(UsageEvent.created_at >= month)
            .group_by(User.id, UsageEvent.kind)
        )
    ).all()
    users: dict[int, dict] = {}
    for tg_id, username, kind, amount in per_user:
        row = users.setdefault(tg_id, {"tg_id": tg_id, "username": username, "turns": 0, "tts_chars": 0, "stt": 0})
        row[KIND_FIELDS[kind]] = amount
    donations_count, donations_xtr = (
        await session.execute(select(func.count(Donation.id), func.coalesce(func.sum(Donation.amount), 0)))
    ).one()
    return {
        "month": month.strftime("%Y-%m"),
        "turns": totals.get("turn", 0),
        "tts_chars": totals.get("tts_chars", 0),
        "stt": totals.get("stt", 0),
        "char_cap": settings.tts_monthly_char_cap,
        "donations_count": donations_count,
        "donations_xtr": donations_xtr,
        "users": sorted(users.values(), key=lambda row: row["turns"], reverse=True),
    }

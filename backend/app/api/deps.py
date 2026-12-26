"""FastAPI dependencies: DB session and the authenticated Telegram user."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import AuthError, validate_init_data
from app.db.models import Campaign, Character, User, UserSettings
from app.game.party import is_member, user_character


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Yield a session bound to the app's engine."""
    async with request.app.state.sessionmaker() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def get_current_user(request: Request, session: SessionDep) -> User:
    """Resolve the user from the `Authorization: tma <initData>` header.

    Raises:
        HTTPException: 401 if the header is missing or initData is invalid.
    """
    scheme, _, init_data = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "tma" or not init_data:
        raise HTTPException(status_code=401, detail="missing tma authorization")
    try:
        data = validate_init_data(init_data, request.app.state.settings.bot_token)
    except AuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    tg_user = data.get("user") or {}
    tg_id = tg_user.get("id")
    if not isinstance(tg_id, int):
        raise HTTPException(status_code=401, detail="initData has no user")
    user = (await session.execute(select(User).where(User.tg_id == tg_id))).scalar_one_or_none()
    if user is None:
        user = User(tg_id=tg_id, username=tg_user.get("username"))
        session.add(user)
        await session.commit()
    return user


UserDep = Annotated[User, Depends(get_current_user)]


async def get_user_settings(user: User, session: AsyncSession) -> UserSettings:
    """Return (creating if needed) the user's preferences row."""
    row = (await session.execute(select(UserSettings).where(UserSettings.user_id == user.id))).scalar_one_or_none()
    if row is None:
        row = UserSettings(user_id=user.id)
        session.add(row)
        await session.commit()
    return row


async def set_active_campaign(user: User, campaign_id: int | None, session: AsyncSession) -> None:
    row = await get_user_settings(user, session)
    row.active_campaign_id = campaign_id
    await session.commit()


async def get_active_campaign(user: User, session: AsyncSession) -> Campaign | None:
    """The user's active game slot; falls back to the newest campaign (legacy users)."""
    row = await get_user_settings(user, session)
    if row.active_campaign_id is not None:
        campaign = await session.get(Campaign, row.active_campaign_id)
        if campaign is not None and await is_member(session, user.id, campaign):
            return campaign
    campaign = (
        await session.execute(select(Campaign).where(Campaign.user_id == user.id).order_by(Campaign.id.desc()).limit(1))
    ).scalar_one_or_none()
    if campaign is not None:
        row.active_campaign_id = campaign.id
        await session.commit()
    return campaign


async def get_active_character(user: User, session: AsyncSession) -> Character | None:
    campaign = await get_active_campaign(user, session)
    if campaign is None:
        return None
    return await user_character(session, user.id, campaign)

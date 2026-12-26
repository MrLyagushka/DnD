"""Invite links and joining a campaign."""

import secrets

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import func, select

from app.api.deps import SessionDep, UserDep, set_active_campaign
from app.db.models import Campaign, CampaignMember
from app.game.party import is_member, party_characters, return_to_party

router = APIRouter(prefix="/api", tags=["party"])
MAX_PARTY = 4


@router.post("/slots/{campaign_id}/invite")
async def invite(campaign_id: int, request: Request, user: UserDep, session: SessionDep) -> dict:
    campaign = await session.get(Campaign, campaign_id)
    if campaign is None or campaign.user_id != user.id:
        raise HTTPException(status_code=404, detail="игра не найдена")
    if campaign.system != "5e" or not await party_characters(session, campaign):
        raise HTTPException(status_code=409, detail="сначала создай персонажа (совместная игра — только 5e)")
    if not campaign.invite_code:
        campaign.invite_code = secrets.token_urlsafe(8)
        await session.commit()
    bot = request.app.state.bot
    if bot is None:
        raise HTTPException(status_code=503, detail="бот не настроен")
    me = await bot.get_me()
    return {"link": f"https://t.me/{me.username}?start=join_{campaign.invite_code}"}


@router.post("/join/{code}")
async def join(code: str, user: UserDep, session: SessionDep) -> dict:
    campaign = (await session.execute(select(Campaign).where(Campaign.invite_code == code))).scalar_one_or_none()
    if campaign is None:
        raise HTTPException(status_code=404, detail="приглашение не найдено")
    if campaign.dead:
        raise HTTPException(status_code=409, detail="этот мир погиб")
    if not await is_member(session, user.id, campaign):
        count = (await session.execute(
            select(func.count(CampaignMember.id)).where(CampaignMember.campaign_id == campaign.id))).scalar_one()
        if count + 1 >= MAX_PARTY:
            raise HTTPException(status_code=409, detail="партия уже полная")
        session.add(CampaignMember(campaign_id=campaign.id, user_id=user.id))
        await session.flush()
        await return_to_party(session, user.id, campaign)
    await set_active_campaign(user, campaign.id, session)
    return {"active_campaign_id": campaign.id}

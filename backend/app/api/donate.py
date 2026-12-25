"""Donate API: Stars invoice links for the Web App and requisites from config."""

from typing import Literal

from aiogram.types import LabeledPrice
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.deps import SessionDep, UserDep
from app.db.models import Donation

router = APIRouter(prefix="/api/donate", tags=["donate"])

DONATE_AMOUNTS = (50, 200, 500)
INVOICE_TITLE = "Поддержка Simple DnD"
INVOICE_DESCRIPTION = "Спасибо! Донат помогает оплачивать сервер и ИИ-рассказчика."


class InvoiceRequest(BaseModel):
    """Body of POST /api/donate/invoice; amount is Stars (XTR)."""

    amount: Literal[50, 200, 500]


async def record_donation(sessionmaker: async_sessionmaker, tg_id: int, amount: int, charge_id: str) -> None:
    """Store a successful Stars payment; duplicate charge_id (webhook replay) is ignored."""
    async with sessionmaker() as session:
        exists = (await session.execute(select(Donation.id).where(Donation.charge_id == charge_id))).first()
        if exists is None:
            session.add(Donation(tg_id=tg_id, amount=amount, charge_id=charge_id))
            await session.commit()


@router.get("/info")
async def info(request: Request, user: UserDep, session: SessionDep) -> dict:
    settings = request.app.state.settings
    return {
        "stars_enabled": request.app.state.bot is not None,
        "amounts": list(DONATE_AMOUNTS),
        "card": settings.donate_card,
        "sbp_phone": settings.donate_sbp_phone,
        "crypto_wallet": settings.donate_crypto_wallet,
    }


@router.post("/invoice")
async def invoice(body: InvoiceRequest, request: Request, user: UserDep) -> dict:
    bot = request.app.state.bot
    if bot is None:
        raise HTTPException(status_code=503, detail="бот не настроен: заполни BOT_TOKEN")
    try:
        link = await bot.create_invoice_link(
            title=INVOICE_TITLE,
            description=INVOICE_DESCRIPTION,
            payload=f"donate:{body.amount}:{user.tg_id}",
            provider_token="",
            currency="XTR",
            prices=[LabeledPrice(label="Поддержка проекта", amount=body.amount)],
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"не удалось создать счёт Stars: {exc}") from exc
    return {"link": link}

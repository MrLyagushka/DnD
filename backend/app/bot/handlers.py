"""Telegram bot handlers: commands, Web App button and Stars donations."""

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LabeledPrice,
    Message,
    PreCheckoutQuery,
    WebAppInfo,
)
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.donate import DONATE_AMOUNTS, INVOICE_DESCRIPTION, INVOICE_TITLE, record_donation
from app.config import Settings


def build_router(settings: Settings, sessionmaker: async_sessionmaker) -> Router:
    """Build the command router bound to the given settings and DB session factory."""
    router = Router(name="commands")

    @router.message(CommandStart(deep_link=True, magic=F.args.startswith("join_")))
    async def cmd_join(message: Message, command: CommandObject) -> None:
        url = f"https://{settings.domain}/?join={command.args[5:]}"
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="⚔️ Присоединиться", web_app=WebAppInfo(url=url))]]
        )
        await message.answer(text="Тебя пригласили в совместную игру!", reply_markup=keyboard)

    @router.message(CommandStart())
    async def cmd_start(message: Message) -> None:
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="⚔️ Играть", web_app=WebAppInfo(url=f"https://{settings.domain}/"))]
            ]
        )
        await message.answer(
            text=(
                "Привет! Это Simple DnD — приключение, где рассказчик и все NPC — ИИ.\n"
                "Жми «Играть», чтобы открыть игру."
            ),
            reply_markup=keyboard,
        )

    @router.message(Command("help"))
    async def cmd_help(message: Message) -> None:
        await message.answer(text="/start — открыть игру\n/help — эта справка\n/donate — поддержать проект")

    @router.message(Command("donate"))
    async def cmd_donate(message: Message) -> None:
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=f"⭐ {amount}", callback_data=f"donate:{amount}")]
                for amount in DONATE_AMOUNTS
            ]
        )
        await message.answer(
            text="Поддержи проект звёздами Telegram — они оплачивают сервер и ИИ-рассказчика. Выбери сумму:",
            reply_markup=keyboard,
        )

    @router.callback_query(F.data.startswith("donate:"))
    async def donate_button(callback: CallbackQuery) -> None:
        try:
            amount = int((callback.data or "").split(":", 1)[1])
        except (IndexError, ValueError):
            amount = 0
        if amount not in DONATE_AMOUNTS:
            await callback.answer(text="Неизвестная сумма", show_alert=True)
            return
        await callback.answer()
        if callback.message is None:
            return
        await callback.message.answer_invoice(
            title=INVOICE_TITLE,
            description=INVOICE_DESCRIPTION,
            payload=f"donate:{amount}:{callback.from_user.id}",
            provider_token="",
            currency="XTR",
            prices=[LabeledPrice(label="Поддержка проекта", amount=amount)],
        )

    @router.pre_checkout_query()
    async def pre_checkout(query: PreCheckoutQuery) -> None:
        await query.answer(ok=True)

    @router.message(F.successful_payment)
    async def successful_payment(message: Message) -> None:
        payment = message.successful_payment
        if payment is None or message.from_user is None:
            return
        await record_donation(
            sessionmaker,
            tg_id=message.from_user.id,
            amount=payment.total_amount,
            charge_id=payment.telegram_payment_charge_id,
        )
        await message.answer(
            text=f"Спасибо за поддержку! ⭐ {payment.total_amount} получены. Приключение продолжается 🕯️"
        )

    return router

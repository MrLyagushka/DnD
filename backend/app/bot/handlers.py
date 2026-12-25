"""Telegram bot command handlers (stage 0)."""

from aiogram import Router
from aiogram.filters import Command, CommandStart
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message, WebAppInfo

from app.config import Settings


def build_router(settings: Settings) -> Router:
    """Build the command router bound to the given settings."""
    router = Router(name="commands")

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
        await message.answer(text="Донаты появятся позже — спасибо за поддержку!")

    return router

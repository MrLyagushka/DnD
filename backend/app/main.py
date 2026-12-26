"""FastAPI application: bot webhook, auth API and static Web App hosting."""

import hmac
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import Update
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from openai import AsyncOpenAI
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import async_sessionmaker

import app.db.models  # noqa: F401  — регистрирует таблицы в Base.metadata
from app.api.party import router as party_router
from app.api.auth import AuthError, validate_init_data
from app.api.chat import router as chat_router
from app.api.donate import router as donate_router
from app.api.game import router as game_router
from app.api.settings import router as settings_router
from app.api.slots import router as slots_router
from app.api.story import router as story_router
from app.api.usage import router as usage_router
from app.api.voice import router as voice_router
from app.bot.handlers import build_router
from app.config import Settings, get_settings
from app.db.database import init_db, make_engine


class AuthRequest(BaseModel):
    """Body of POST /api/auth."""

    init_data: str


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the FastAPI app; the bot is enabled only when a token is set."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = make_engine(settings.data_dir)
        await init_db(engine)
        app.state.engine = engine
        app.state.sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
        app.state.llm = (
            AsyncOpenAI(api_key=settings.llm_api_key, base_url=settings.llm_base_url) if settings.llm_api_key else None
        )
        if settings.bot_token:
            bot = Bot(token=settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
            dispatcher = Dispatcher()
            dispatcher.include_router(build_router(settings, app.state.sessionmaker))
            app.state.bot = bot
            app.state.dispatcher = dispatcher
        yield
        if app.state.bot is not None:
            await app.state.bot.session.close()
        if app.state.llm is not None:
            await app.state.llm.close()
        await engine.dispose()

    app = FastAPI(title="Simple-DnD", lifespan=lifespan)
    app.state.settings = settings
    app.state.bot = None
    app.state.dispatcher = None
    app.state.llm = None

    @app.middleware("http")
    async def no_cache_index(request: Request, call_next):
        # Telegram WebView кэширует входную страницу: без no-cache после деплоя виден старый UI.
        response = await call_next(request)
        if request.url.path in ("/", "/index.html"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    app.state.turn_locks = {}
    app.include_router(party_router)
    app.include_router(game_router)
    app.include_router(chat_router)
    app.include_router(slots_router)
    app.include_router(settings_router)
    app.include_router(voice_router)
    app.include_router(donate_router)
    app.include_router(usage_router)
    app.include_router(story_router)

    @app.get("/api/health")
    async def health() -> dict:
        return {
            "status": "ok",
            "stage": 6,
            "bot_configured": bool(settings.bot_token),
            "llm_configured": bool(settings.llm_api_key),
        }

    @app.post("/api/auth")
    async def auth(body: AuthRequest) -> dict:
        try:
            data = validate_init_data(body.init_data, settings.bot_token)
        except AuthError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        return {"user": data.get("user"), "auth_date": int(data["auth_date"])}

    @app.post("/bot")
    async def bot_webhook(request: Request) -> JSONResponse:
        bot = request.app.state.bot
        dispatcher = request.app.state.dispatcher
        if bot is None or dispatcher is None:
            raise HTTPException(status_code=503, detail="bot is not configured")
        if settings.webhook_secret:
            header = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
            if not hmac.compare_digest(header, settings.webhook_secret):
                raise HTTPException(status_code=403, detail="invalid secret token")
        update = Update.model_validate(await request.json(), context={"bot": bot})
        await dispatcher.feed_update(bot=bot, update=update)
        return JSONResponse({"ok": True})

    static_dir = Path(settings.static_dir)
    if static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")

    return app


app = create_app()

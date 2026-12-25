"""Story generation: задумка игрока → название + завязка + скрытый секрет мастера."""

import json
import logging

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.deps import UserDep
from app.llm.prompts import STORY_GEN_SYSTEM

router = APIRouter(prefix="/api/story", tags=["story"])
logger = logging.getLogger(__name__)

# Секрет НЕ уходит в браузер: висит в памяти до создания игры (один на пользователя).
_pending_secrets: dict[int, str] = {}


class StoryRequest(BaseModel):
    """Body of POST /api/story/generate."""

    premise: str = Field(min_length=1, max_length=2000)


def take_pending_secret(user_id: int) -> str:
    """Забрать сгенерированный секрет при создании игры (одноразово)."""
    return _pending_secrets.pop(user_id, "")


def _parse_story(raw: str) -> dict:
    text = raw.strip()
    if text.startswith("```"):
        text = text.strip("`").strip()
        if text.startswith("json"):
            text = text[4:].strip()
    data = json.loads(text)
    title = str(data["title"]).strip()[:60]
    story = str(data["story"]).strip()[:4000]
    secret = str(data["secret"]).strip()[:2000]
    if not title or not story or not secret:
        raise ValueError("пустые поля истории")
    return {"title": title, "story": story, "secret": secret}


@router.post("/generate")
async def generate(body: StoryRequest, request: Request, user: UserDep) -> dict:
    """Сгенерировать завязку по задумке; секрет остаётся на сервере."""
    if not body.premise.strip():
        raise HTTPException(status_code=422, detail="опиши задумку истории")
    llm = request.app.state.llm
    if llm is None:
        raise HTTPException(status_code=503, detail="LLM не настроен: заполни LLM_API_KEY")
    settings = request.app.state.settings
    try:
        response = await llm.chat.completions.create(
            model=settings.narrator_model,
            messages=[
                {"role": "system", "content": STORY_GEN_SYSTEM},
                {"role": "user", "content": body.premise.strip()},
            ],
        )
    except Exception as exc:
        logger.warning("story generation call failed: %s", exc)
        raise HTTPException(status_code=502, detail="не удалось связаться с моделью — попробуй ещё раз") from exc
    try:
        data = _parse_story(response.choices[0].message.content or "")
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        logger.warning("story generation returned unparseable answer")
        raise HTTPException(status_code=502, detail="модель вернула непонятный ответ — попробуй ещё раз") from exc
    _pending_secrets[user.id] = data["secret"]
    return {"title": data["title"], "story": data["story"]}

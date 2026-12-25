# Simple-DnD

Telegram-бот + Web App для игры в DnD: рассказчик и все NPC — ИИ (Qwen через OpenAI-совместимый API), игрок — человек. Русский язык, долгие кампании, озвучка и ввод голосом.

Полный план: [PLAN.md](PLAN.md). Сейчас реализованы **этапы 0–6**: каркас, игровое ядро (персонаж, лист, кубики/проверки, сложность), **ИИ-рассказчик** (SSE-чат, инструменты с кубиками на стороне кода, журнал мира), **память долгих кампаний** (саммари сцен → сводки арок, бюджет промпта; полная история всегда в SQLite), **голос** (🎤 тап-запись → STT zveno, ▶ озвучка сообщений Yandex SpeechKit + «озвучивать всё», настройки голоса/скорости, серверный кэш, месячный лимит), **бой + уровни/XP** (инициатива, атаки игрока/врагов и HP врагов в движке, смерть в бою → откат к началу боя + нарративный штраф, XP с порогами уровней и +3 HP за уровень), **слоты игр** (до 5 кампаний: переключение, новая игра, удаление с подтверждением) и **донаты** (⭐ Telegram Stars 50/200/500 через /donate и экран «💝 Поддержать проект» в настройках; реквизиты карта/СБП/крипта — из .env, пусто = блок скрыт; usage-статистика за месяц только для админа с `ADMIN_ID`; кнопка «DnD 5e» открывает заглушку). Для игры нужен `LLM_API_KEY` в `.env` (провайдер [zveno.ai](https://zveno.ai/docs), OpenAI-compatible, оплата в рублях); для озвучки — `YANDEX_TTS_API_KEY` (Yandex Cloud SpeechKit, платно).

## Стек

- Backend: Python 3.12, FastAPI + aiogram 3 (webhook в одном процессе), SQLAlchemy 2 async + SQLite
- Frontend: Vite + React 18 + TypeScript, Telegram Web App SDK
- Деплой: Docker (только app) + системный Caddy VPS (авто-HTTPS, reverse_proxy на 127.0.0.1:${APP_PORT:-8001})

## Локальная разработка (NixOS)

Быстрый путь — Makefile (каждая цель сама заворачивается в нужный `nix-shell`):

```bash
nix-shell -p gnumake --run 'make env'    # .env из .env.example (существующий не трогает)
nix-shell -p gnumake --run 'make venv'   # .venv + backend[dev]
nix-shell -p gnumake --run 'make test'   # pytest
nix-shell -p gnumake --run 'make lint'   # ruff check + format --check
nix-shell -p gnumake --run 'make build'  # сборка фронтенда -> deploy/web (коммитится, для VPS)
# make dev-backend / make dev-frontend — дев-серверы; make up / down / logs / deploy — docker
```

Ручной путь — ПО не ставится глобально, всё через `nix-shell -p`:

```bash
nix-shell -p python312 nodejs_22 gcc ruff --run 'bash'
# greenlet (зависимость SQLAlchemy asyncio) — pip-колесо с C-расширением, нужна libstdc++:
export LD_LIBRARY_PATH="$(dirname "$(gcc -print-file-name=libstdc++.so.6)")${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"

# backend
python -m venv .venv && source .venv/bin/activate
pip install -e "backend[dev]"
uvicorn app.main:app --reload --app-dir backend   # http://localhost:8000

# frontend (в другом терминале, внутри того же nix-shell)
cd frontend && npm install && npm run dev          # http://localhost:5173, /api проксируется на :8000

# тесты и линт (ruff на NixOS — из nixpkgs: pip-колесо ruff не запускается, stub-ld)
pytest backend/tests
nix-shell -p ruff --run 'ruff check backend && ruff format --check backend'
```

Без `BOT_TOKEN` приложение работает в API-only режиме (бот отключён, `/bot` → 503) — удобно для локальной разработки.

## Конфигурация

Скопируй `.env.example` → `.env` и заполни: `BOT_TOKEN`, `LLM_API_KEY` (ключ zveno.ai), `YANDEX_TTS_API_KEY` (Api-Key Yandex Cloud с ролью `ai.speechkit-tts.user`), `DOMAIN`, `ADMIN_ID` (Telegram ID админа для usage-статистики; узнать у @userinfobot). Реквизиты донатов `DONATE_CARD` / `DONATE_SBP_PHONE` / `DONATE_CRYPTO_WALLET` — опционально (видны всем пользователям бота; пусто = блок скрыт). Модель рассказчика — `NARRATOR_MODEL` (выбора модели в UI нет). Никогда не коммить `.env`.

## Деплой на VPS

1. Домен: A-запись на IP сервера; порты 80/443 открыты.
2. На сервере: docker + compose plugin, склонировать репозиторий, заполнить `.env`.
3. Системный Caddy (уже установлен как служба): добавить блок из `deploy/Caddyfile` в `/etc/caddy/Caddyfile` (заменив домен), затем `systemctl reload caddy`. Контейнерного Caddy у нас нет — app слушает только `127.0.0.1:8001` (порт меняется через `APP_PORT` в `.env`; 8000 на VPS занят другим проектом).
4. `make deploy` — соберёт образ, поднимет app, проверит `/api/health` и зарегистрирует webhook бота (на сервере нужен `make`, например `apt install make`; nix-shell там не нужен).

**Фронтенд на сервере НЕ собирается** (VPS от этого ложится): статика собирается на ноуте (`make build` → `deploy/web`) и лежит в git. После любых изменений фронта — `make build` на ноуте, закоммитить `deploy/web`, на сервере `git pull && make deploy`.

Бэкап: всё состояние в `data/app.db` (SQLite) — достаточно копировать этот файл.

## Этапы

0. Каркас ✓
1. Игровое ядро (персонаж, кубики, проверки) ✓
2. ИИ-рассказчик (LLM, SSE-чат) ✓
3. Память долгих кампаний ✓
4. Голос (STT/TTS) ✓
5. Бой и уровни ✓
6. Донаты (Stars + реквизиты), 5e-заглушка, usage-статистика ✓ ← **сейчас**
7. Продакшен-деплой
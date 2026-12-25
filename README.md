# Simple-DnD

Telegram-бот + Web App для игры в DnD: рассказчик и все NPC — ИИ (Qwen через OpenAI-совместимый API), игрок — человек. Русский язык, долгие кампании, озвучка и ввод голосом.

Полный план: [PLAN.md](PLAN.md). Сейчас реализованы **этапы 0–9**: каркас, игровое ядро (персонаж, лист, кубики/проверки, сложность), **ИИ-рассказчик** (SSE-чат, инструменты с кубиками на стороне кода, журнал мира), **память долгих кампаний** (саммари сцен → сводки арок, бюджет промпта; полная история всегда в SQLite), **голос** (🎤 тап-запись → STT zveno, ▶ озвучка сообщений Yandex SpeechKit + «озвучивать всё», настройки голоса/скорости, серверный кэш, месячный лимит), **бой + уровни/XP** (инициатива, атаки игрока/врагов и HP врагов в движке, смерть в бою → откат к началу боя + нарративный штраф, XP с порогами уровней и +3 HP за уровень), **слоты игр** (до 5 кампаний: переключение, новая игра, удаление с подтверждением), **донаты** (⭐ Telegram Stars 50/200/500 через /donate и экран «💝 Поддержать проект» в настройках; реквизиты карта/СБП/крипта — из .env, пусто = блок скрыт; usage-статистика за месяц только для админа с `ADMIN_ID`), **DnD 5e-ядро + прокачка** и **генерация истории по задумке игрока со скрытым секретом мастера + гибкое создание 5e-персонажа** (массив характеристик, раса, выбор навыков). Для игры нужен `LLM_API_KEY` в `.env` (провайдер [zveno.ai](https://zveno.ai/docs), OpenAI-compatible, оплата в рублях); для озвучки — `YANDEX_TTS_API_KEY` (Yandex Cloud SpeechKit, платно).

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

## Продакшен-операции (этап 7)

- **Smoke-тест** после деплоя: `make smoke` — проверяет `/api/health`, статику и что webhook бота смотрит на `https://DOMAIN/bot`.
- **Бэкап**: `make backup` — онлайн-бэкап SQLite через sqlite3 backup API внутри контейнера (не блокирует игру), файл `data/backups/app-ДАТА.db`, ротация — последние 14. Всё состояние игры в этом файле.
- **Автобэкап по cron** (на VPS, `crontab -e`): `0 4 * * * cd ~/DnD && make backup >> ~/dnd-backup.log 2>&1`
- **Восстановление**: `cd ~/DnD/deploy && docker compose stop app && cp ../data/backups/app-ДАТА.db ../data/app.db && docker compose start app`
- **Webhook**: `make deploy` регистрирует его с `allowed_updates=["message","callback_query","pre_checkout_query"]` — без callback_query/pre_checkout_query не работают кнопки донатов и оплата Stars.
- **Swap на VPS** (рекомендуется: 0 B swap, dockerd падал при нехватке RAM; обратимо — `swapoff /swapfile && rm /swapfile` + удалить строку из fstab, цена — 2 ГБ диска):
  ```bash
  df -h /                      # сначала проверь свободное место
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
  sudo mkswap /swapfile && sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
  swapon --show
  ```

## Этапы

0. Каркас ✓
1. Игровое ядро (персонаж, кубики, проверки) ✓
2. ИИ-рассказчик (LLM, SSE-чат) ✓
3. Память долгих кампаний ✓
4. Голос (STT/TTS) ✓
5. Бой и уровни ✓
6. Донаты (Stars + реквизиты), 5e-заглушка, usage-статистика ✓
7. Продакшен-деплой (smoke, бэкап SQLite, webhook) ✓
8. DnD 5e-ядро + прокачка ✓
9. Генерация истории + гибкое создание персонажа ✓ ← **сейчас**

## DnD 5e (ядро)

Новые игры создаются с выбором правил: **Демо (лайт)** или **DnD 5e (ядро)**; старые слоты остаются на демо. В 5e: 18 навыков (при создании выбираешь 2 из списка класса), бонус мастерства, спасброски, проверки навыков, бой по 5e (крит 20 ×2), ячейки заклинаний (волшебник — полный кастер, следопыт — полукастер), короткий/длинный отдых, кумулятивный XP по таблице 5e и повышения характеристик (+2) на 4/8/12/16/19 уровнях — игрок распределяет их в листе персонажа. Всю арифметику считает код, рассказчик только описывает.

## Генерация истории и гибкое создание (этап 9)

- **Своя задумка**: в форме создания игры поле «Подробности новой истории» — опиши, во что хочется поиграть, и нажми «✨ Сгенерировать историю». ИИ придумает название и завязку; их можно отредактировать под себя или перегенерировать («🔄 Ещё вариант»). Без генерации рассказчик импровизирует как раньше.
- **Секрет мастера**: вместе с завязкой генерируется скрытый поворот, который знает только рассказчик. В браузер он не приходит и игроку не показывается — в интерфейсе только пометка «🔒 скрыт». Рассказчик ведёт к разгадке постепенно и не раскрывает секрет напрямую.
- **Конструктор 5e-персонажа**: стандартный массив 15/14/13/12/10/8 (расставь по характеристикам; есть преднастройка по архетипу), раса (человек, эльф, дворф, полурослик, полуорк, тифлинг — бонусы к характеристикам), выбор 2 навыков из списка класса. Демо-персонажи создаются по-старому.
- Название кампании из генерации становится именем слота в «Мои игры». Новых строк в `.env` не нужно; колонки `story`/`dm_secret` добавляются в SQLite автоматически при старте.
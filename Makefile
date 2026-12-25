# Simple-DnD: обёртки под NixOS — всё ПО через nix-shell, ничего глобально.
# make запускается из nix-shell -p gnumake (или системного make, если есть).
# На VPS нужен только make + docker + curl + bash (nix-shell там не используется).

SHELL := bash
.ONESHELL:
.SHELLFLAGS := -eu -o pipefail -c

PY_SHELL = nix-shell -p python312 gcc --run
NODE_SHELL = nix-shell -p nodejs_22 --run
RUFF_SHELL = nix-shell -p ruff --run
LIBSTD = export LD_LIBRARY_PATH="$$(dirname "$$(gcc -print-file-name=libstdc++.so.6)")$${LD_LIBRARY_PATH:+:$$LD_LIBRARY_PATH}"

.PHONY: env venv tts-model test lint format build dev-backend dev-frontend up down logs deploy

env: ## создать .env из .env.example (существующий не трогает)
	@cp -n .env.example .env
	echo "Заполни .env: BOT_TOKEN, LLM_API_KEY, DOMAIN"

venv: ## создать .venv и поставить backend[dev]
	$(PY_SHELL) 'python -m venv .venv && .venv/bin/pip install -e "backend[dev]"'

test: ## pytest
	$(PY_SHELL) '$(LIBSTD); .venv/bin/pytest backend/tests -q'

lint: ## ruff check + format --check
	$(RUFF_SHELL) 'ruff check backend && ruff format --check backend'

format: ## ruff autofix + format
	$(RUFF_SHELL) 'ruff check --fix backend && ruff format backend'

build: ## сборка фронтенда -> deploy/web (для VPS; сервер сам не собирает)
	$(NODE_SHELL) 'cd frontend && npm install && npm run build'
	rm -rf deploy/web
	cp -r frontend/dist deploy/web

tts-model: ## Piper-модель для локальной озвучки (скачивается один раз, ~21 МБ)
	if [[ ! -d models/vits-piper-ru_RU-dmitri-medium-int8 ]]; then
	  mkdir -p models
	  $(PY_SHELL) "python -c 'import os, urllib.request, tarfile; urllib.request.urlretrieve(\"https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-ru_RU-dmitri-medium-int8.tar.bz2\", \"models/piper.tar.bz2\"); tarfile.open(\"models/piper.tar.bz2\").extractall(\"models\"); os.remove(\"models/piper.tar.bz2\")'"
	fi

dev-backend: tts-model ## uvicorn с reload на :8000
	$(PY_SHELL) '$(LIBSTD); .venv/bin/uvicorn app.main:app --reload --app-dir backend'

dev-frontend: ## vite dev на :5173 (прокси /api -> :8000)
	$(NODE_SHELL) 'cd frontend && npm run dev'

up: ## docker compose up (на VPS)
	cd deploy && docker compose up -d --build

down: ## docker compose down
	cd deploy && docker compose down

logs: ## логи контейнеров
	cd deploy && docker compose logs -f --tail=100

deploy: ## полный деплой на VPS: compose + health + webhook (статика уже в deploy/web)
	if [[ ! -f .env ]]; then
	  echo "Ошибка: создай .env (make env) и заполни его." >&2; exit 1
	fi
	set -a; source .env; set +a
	if [[ -z "$${BOT_TOKEN:-}" || -z "$${DOMAIN:-}" || "$${DOMAIN}" == "localhost" ]]; then
	  echo "Ошибка: в .env должны быть заполнены BOT_TOKEN и DOMAIN (не localhost)." >&2; exit 1
	fi
	if [[ ! -f deploy/web/index.html ]]; then
	  echo "Ошибка: нет deploy/web/index.html. Собери фронт на ноуте (make build) и закоммить deploy/web — сервер сам не собирает." >&2; exit 1
	fi
	cd deploy && docker compose up -d --build
	app_port="$${APP_PORT:-8001}"
	for _ in $$(seq 1 30); do
	  curl -fsS "http://127.0.0.1:$${app_port}/api/health" >/dev/null 2>&1 && break
	  sleep 1
	done
	curl -fsS "http://127.0.0.1:$${app_port}/api/health"; echo
	secret_args=()
	if [[ -n "$${WEBHOOK_SECRET:-}" ]]; then
	  secret_args=(--data-urlencode "secret_token=$${WEBHOOK_SECRET}")
	fi
	curl -fsS "https://api.telegram.org/bot$${BOT_TOKEN}/setWebhook" \
	  --data-urlencode "url=https://$${DOMAIN}/bot" \
	  --data-urlencode "allowed_updates=[\"message\"]" \
	  "$${secret_args[@]}"
	echo
	echo "Готово: app на 127.0.0.1:$${app_port}, webhook https://$${DOMAIN}/bot"
	echo "Если ещё не сделано: добавь блок из deploy/Caddyfile в /etc/caddy/Caddyfile (домен $${DOMAIN}, порт $${app_port}) и выполни: systemctl reload caddy"

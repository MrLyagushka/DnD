# Simple-DnD: обёртки под NixOS — всё ПО через nix-shell, ничего глобально.
# make запускается из nix-shell -p gnumake (или системного make, если есть).

PY_SHELL = nix-shell -p python312 gcc --run
NODE_SHELL = nix-shell -p nodejs_22 --run
RUFF_SHELL = nix-shell -p ruff --run
LIBSTD = export LD_LIBRARY_PATH="$$(dirname "$$(gcc -print-file-name=libstdc++.so.6)")$${LD_LIBRARY_PATH:+:$$LD_LIBRARY_PATH}"

.PHONY: env venv test lint format build dev-backend dev-frontend up down logs deploy

env: ## создать .env из .env.example (существующий не трогает)
	cp -n .env.example .env
	@echo "Заполни .env: BOT_TOKEN, DASHSCOPE_API_KEY, DOMAIN"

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

dev-backend: ## uvicorn с reload на :8000
	$(PY_SHELL) '$(LIBSTD); .venv/bin/uvicorn app.main:app --reload --app-dir backend'

dev-frontend: ## vite dev на :5173 (прокси /api -> :8000)
	$(NODE_SHELL) 'cd frontend && npm run dev'

up: ## docker compose up (на VPS)
	cd deploy && docker compose up -d --build

down: ## docker compose down
	cd deploy && docker compose down

logs: ## логи контейнеров
	cd deploy && docker compose logs -f --tail=100

deploy: ## полный деплой: сборка + compose + webhook
	bash deploy/deploy.sh
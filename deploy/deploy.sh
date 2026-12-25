#!/usr/bin/env bash
# Деплой Simple-DnD на VPS: сборка, запуск, регистрация webhook бота.
# Требования: docker + docker compose plugin, ../.env заполнен, домен A-записью на этот сервер.
set -euo pipefail
cd "$(dirname "$0")"

if [[ ! -f ../.env ]]; then
  echo "Ошибка: создай ../.env из корневого .env.example и заполни его." >&2
  exit 1
fi

set -a
source ../.env
set +a

if [[ -z "${BOT_TOKEN:-}" || -z "${DOMAIN:-}" || "${DOMAIN}" == "localhost" ]]; then
  echo "Ошибка: в ../.env должны быть заполнены BOT_TOKEN и DOMAIN (не localhost)." >&2
  exit 1
fi

if [[ ! -f web/index.html ]]; then
  echo "Ошибка: нет deploy/web/index.html. Собери фронт на ноуте (make build) и закоммить deploy/web — сервер сам не собирает." >&2
  exit 1
fi

docker compose up -d --build

secret_args=()
if [[ -n "${WEBHOOK_SECRET:-}" ]]; then
  secret_args=(--data-urlencode "secret_token=${WEBHOOK_SECRET}")
fi
curl -fsS "https://api.telegram.org/bot${BOT_TOKEN}/setWebhook" \
  --data-urlencode "url=https://${DOMAIN}/bot" \
  --data-urlencode "allowed_updates=[\"message\"]" \
  "${secret_args[@]}"
echo
echo "Готово: https://${DOMAIN} (webhook: https://${DOMAIN}/bot)"
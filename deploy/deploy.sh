#!/usr/bin/env bash
# Деплой Simple-DnD на VPS: сборка образа, запуск app, регистрация webhook бота.
# Требования: docker + compose plugin, ../.env заполнен, домен A-записью на сервер,
# системный Caddy с блоком из deploy/Caddyfile (HTTPS терминирует он, не контейнер).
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

app_port="${APP_PORT:-8001}"
for _ in $(seq 1 30); do
  curl -fsS "http://127.0.0.1:${app_port}/api/health" >/dev/null 2>&1 && break
  sleep 1
done
curl -fsS "http://127.0.0.1:${app_port}/api/health"
echo

secret_args=()
if [[ -n "${WEBHOOK_SECRET:-}" ]]; then
  secret_args=(--data-urlencode "secret_token=${WEBHOOK_SECRET}")
fi
curl -fsS "https://api.telegram.org/bot${BOT_TOKEN}/setWebhook" \
  --data-urlencode "url=https://${DOMAIN}/bot" \
  --data-urlencode "allowed_updates=[\"message\"]" \
  "${secret_args[@]}"
echo
echo "Готово: app на 127.0.0.1:${app_port}, webhook https://${DOMAIN}/bot"
echo "Если ещё не сделано: добавь блок из deploy/Caddyfile в /etc/caddy/Caddyfile (домен ${DOMAIN}, порт ${app_port}) и выполни: systemctl reload caddy"
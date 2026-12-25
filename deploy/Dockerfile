# Фронтенд собирается ТОЛЬКО на ноуте: make build -> deploy/web (лежит в git).
# На сервере никакой node-сборки — VPS от неё ложится.
FROM python:3.12-slim
WORKDIR /app
COPY backend/ ./backend/
RUN pip install --no-cache-dir ./backend
COPY deploy/web/ ./static/
ENV STATIC_DIR=/app/static DATA_DIR=/app/data
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

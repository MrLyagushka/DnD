# Фронтенд собирается ТОЛЬКО на ноуте: make build -> deploy/web (лежит в git).
# На сервере никакой node-сборки — VPS от неё ложится.
FROM python:3.12-slim
WORKDIR /app
COPY backend/ ./backend/
# torch — CPU-колесом (без CUDA на несколько ГБ), затем backend: зависимость torch уже удовлетворена
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu && pip install --no-cache-dir ./backend
# Silero-модель для локальной озвучки (~40 МБ, качается один раз при сборке образа)
RUN mkdir -p /app/models/silero && python -c "import urllib.request; urllib.request.urlretrieve('https://models.silero.ai/models/tts/ru/v4_ru.pt', '/app/models/silero/v4_ru.pt')"
COPY deploy/web/ ./static/
ENV STATIC_DIR=/app/static DATA_DIR=/app/data TTS_MODEL_DIR=/app/models/silero
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

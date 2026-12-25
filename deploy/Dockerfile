# Фронтенд собирается ТОЛЬКО на ноуте: make build -> deploy/web (лежит в git).
# На сервере никакой node-сборки — VPS от неё ложится.
FROM python:3.12-slim
WORKDIR /app
COPY backend/ ./backend/
RUN pip install --no-cache-dir ./backend
# Piper-модель для локальной озвучки (~21 МБ, качается один раз при сборке образа)
RUN mkdir -p /app/models && python -c "import urllib.request, tarfile; urllib.request.urlretrieve('https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-ru_RU-dmitri-medium-int8.tar.bz2', '/tmp/piper.tar.bz2'); tarfile.open('/tmp/piper.tar.bz2').extractall('/app/models')"
COPY deploy/web/ ./static/
ENV STATIC_DIR=/app/static DATA_DIR=/app/data TTS_MODEL_DIR=/app/models/vits-piper-ru_RU-dmitri-medium-int8
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

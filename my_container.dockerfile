# FastAPI обслуживает сайт и API на одном порту.
FROM python:3.11-slim
WORKDIR /app

# FFmpeg обязателен для /api/merge; libsndfile и rubberband нужны pyCrossfade.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg libsndfile1 rubberband-cli \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY frontend ./frontend
COPY static/style.css static/favicon.ico ./static/

RUN mkdir temp && chown nobody:nogroup temp
USER nobody

# Render и Fly передают назначенный порт переменной PORT
ENV PORT=10000
EXPOSE 10000

CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-10000}"]

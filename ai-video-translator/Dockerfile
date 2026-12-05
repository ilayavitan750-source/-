FROM python:3.13-slim
# ffmpeg (with libass + fribidi + rubberband) and fonts with Hebrew glyphs for burned-in subtitles
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-noto-core fontconfig curl \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app/ app/
COPY scripts/ scripts/
ENV DATA_DIR=/data HF_HOME=/data/hf TRANSLATE_VIDEO_CACHE=/data/cache PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8000
WORKDIR /srv/app
# models are downloaded on first start into /data (kept across restarts/updates)
CMD ["sh", "-c", "python3 /srv/scripts/download_models.py && uvicorn server:app --host 0.0.0.0 --port 8000"]

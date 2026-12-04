# SPDX-License-Identifier: AGPL-3.0-or-later
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DATA_DIR=/app/data \
    ENV_FILE=/app/.env \
    CONFIG_FILE=/app/config/config.yaml \
    DENO_INSTALL=/usr/local \
    MALLOC_ARENA_MAX=2

# MALLOC_ARENA_MAX=2: batasi arena malloc per thread agar RAM tidak membengkak
# (penting di container kecil seperti 256 MB).
# FFmpeg: Bot Stiker dan Bot Music. git: /update. Deno: runtime JavaScript
# yang dibutuhkan yt-dlp untuk YouTube.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg git curl unzip ca-certificates \
    && curl -fsSL https://deno.land/install.sh | sh -s -- -y \
    && apt-get purge -y curl unzip && apt-get autoremove -y \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt requirements-music.txt ./
RUN pip install -r requirements.txt \
    && (pip install -r requirements-music.txt \
        || echo "PERINGATAN: py-tgcalls gagal dipasang; Bot Music tidak akan bisa menyala")

COPY botplatform ./botplatform
COPY setup.py gen_session.py ./

RUN useradd --create-home --uid 1000 bot && mkdir -p /app/data && chown -R bot:bot /app
USER bot
ENV PATH="/home/bot/.local/bin:${PATH}"

# Hanya dipakai hosting container yang butuh health check HTTP (isi env PORT=8080).
EXPOSE 8080

CMD ["python", "-m", "botplatform"]

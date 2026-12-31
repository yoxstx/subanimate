# SUBANIMATIONS — production container
# Runs the Flask site + render API behind Gunicorn with ffmpeg installed.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    SUBANIMATIONS_OPEN=0 \
    SUBANIMATIONS_HOST=0.0.0.0

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt requirements-prod.txt ./
RUN pip install --no-cache-dir -r requirements-prod.txt

COPY . .

# Keep a second copy of the bundled demo outside /app/data. A mounted disk
# hides the image's data directory, so the entrypoint restores the demo once.
RUN mkdir -p /app/seed \
    && cp -R /app/data/videos /app/seed/videos \
    && mkdir -p /app/data

EXPOSE 8000

CMD ["sh", "-c", "mkdir -p /app/data/videos && ([ -f /app/data/videos/DEMO01/final.mp4 ] || cp -R /app/seed/videos/. /app/data/videos/) && exec gunicorn --workers 1 --threads 8 --timeout 900 --bind 0.0.0.0:${PORT:-8000} server.app:app"]

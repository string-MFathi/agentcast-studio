FROM python:3.11-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    CONTROL_PLANE_STANDBY_ON_BOOT=0

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    ffmpeg \
    libpq5 \
    libglib2.0-0 \
    libgl1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.docker.txt ./requirements.docker.txt
RUN pip install --no-cache-dir -r requirements.docker.txt

COPY config ./config
COPY blueprints ./blueprints
COPY assets/fonts ./assets/fonts
COPY src ./src
COPY scripts/backup_postgres.sh ./scripts/backup_postgres.sh
COPY tests ./tests
COPY pytest.ini ./pytest.ini

RUN mkdir -p /app/output /app/logs && chmod +x /app/scripts/backup_postgres.sh

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8080/health || exit 1

CMD ["uvicorn", "src.control_plane.app:app", "--host", "0.0.0.0", "--port", "8080"]

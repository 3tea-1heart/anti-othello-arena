# Optional API image. Builds the static site too, so the container can serve
# both if you put a reverse proxy in front of it.
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# System deps kept minimal: the engine is pure Python.
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY engine ./engine
COPY arena ./arena
COPY evolution ./evolution
COPY backend ./backend
COPY bots ./bots
COPY sdk ./sdk

RUN pip install --upgrade pip && pip install -e ".[backend]"

# Non-root by default.
RUN useradd --create-home --uid 10001 arena \
    && mkdir -p /data/uploads \
    && chown -R arena:arena /app /data
USER arena

ENV AOA_DB=/data/arena.db \
    AOA_UPLOADS=/data/uploads

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/health')"

CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]

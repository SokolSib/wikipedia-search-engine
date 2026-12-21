# syntax=docker/dockerfile:1
# search-api: долгоживущий HTTP-сервис (ДЗ курса "BM25 Search API"), порт 8000, healthcheck GET /health.
# Контекст сборки: корень репозитория (uv workspace). docker compose build search-api

FROM ghcr.io/astral-sh/uv:0.14 AS uv

FROM python:3.14-slim AS build
COPY --from=uv /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app

# 1) только сторонние зависимости — слой в кэше, пока не изменится uv.lock (--frozen: см. db/wse_pages_migrations/Dockerfile).
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-dev --no-install-workspace --package wse-search-api

# 2) пакеты workspace, ставятся обычными (не editable) wheel.
COPY uv.lock pyproject.toml ./
COPY libs ./libs
COPY services/search_api ./services/search_api
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable --package wse-search-api

FROM python:3.14-slim
RUN useradd --create-home --uid 10001 app
COPY --from=build /app/.venv /app/.venv
COPY config /app/config
ENV PATH=/app/.venv/bin:$PATH \
    WSE_CONFIG_DIR=/app/config \
    PYTHONUNBUFFERED=1
USER app
WORKDIR /app
EXPOSE 8000
# Порт из config/search-api.yaml; SEARCH_API__SERVER__PORT его меняет, healthcheck берёт ту же переменную.
# SIGTERM (docker stop): uvicorn перестаёт принимать запросы, запросам в работе даётся server.graceful_shutdown_s.
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import os,sys,urllib.request; port=os.environ.get('SEARCH_API__SERVER__PORT', '8000'); sys.exit(urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=2).status != 200)"]
ENTRYPOINT ["python", "-m", "wse_search_api"]
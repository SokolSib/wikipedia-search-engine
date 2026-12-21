# syntax=docker/dockerfile:1
# Indexer: одноразовый контейнер, запускается после завершения краулера (ДЗ курса "Indexer").
# Контекст сборки: корень репозитория (uv workspace). docker compose build indexer

FROM ghcr.io/astral-sh/uv:0.14 AS uv

FROM python:3.14-slim AS build
COPY --from=uv /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app

# 1) только сторонние зависимости — кэшируются, пока не изменится uv.lock
#    (--frozen: см. db/wse_pages_migrations/Dockerfile).
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-dev --no-install-workspace --package wse-indexer

# 2) пакеты workspace, устанавливаются как обычные (не editable) wheel.
COPY uv.lock pyproject.toml ./
COPY libs ./libs
COPY services/indexer ./services/indexer
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable --package wse-indexer

FROM python:3.14-slim
RUN useradd --create-home --uid 10001 app
COPY --from=build /app/.venv /app/.venv
COPY config /app/config
ENV PATH=/app/.venv/bin:$PATH \
    WSE_CONFIG_DIR=/app/config \
    PYTHONUNBUFFERED=1
USER app
WORKDIR /app
# SIGTERM (docker stop) отменяет прогон: недостроенный индекс удаляется, alias остаётся на предыдущей версии.
STOPSIGNAL SIGTERM
ENTRYPOINT ["python", "-m", "wse_indexer"]

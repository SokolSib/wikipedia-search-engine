# syntax=docker/dockerfile:1
# Crawler: one-shot container, runs after the migrations (course HW "Web Crawler").
# Build context: repository root (uv workspace). docker compose build crawler

FROM ghcr.io/astral-sh/uv:0.14 AS uv

FROM python:3.14-slim AS build
COPY --from=uv /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app

# 1) third-party dependencies only — cached until uv.lock changes (--frozen: see db/wse_pages_migrations/Dockerfile).
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-dev --no-install-workspace --package wse-crawler

# 2) workspace packages, installed as regular (non-editable) wheels.
COPY uv.lock pyproject.toml ./
COPY libs ./libs
COPY services/crawler ./services/crawler
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable --package wse-crawler

FROM python:3.14-slim
RUN useradd --create-home --uid 10001 app
COPY --from=build /app/.venv /app/.venv
COPY config /app/config
ENV PATH=/app/.venv/bin:$PATH \
    WSE_CONFIG_DIR=/app/config \
    PYTHONUNBUFFERED=1
USER app
WORKDIR /app
# SIGTERM (docker stop) is handled like Ctrl+C: connections are closed, the next run resumes.
STOPSIGNAL SIGTERM
ENTRYPOINT ["python", "-m", "wse_crawler"]

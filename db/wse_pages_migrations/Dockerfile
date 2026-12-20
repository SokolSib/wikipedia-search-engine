# syntax=docker/dockerfile:1
# Migrations of the pages database: one-shot container, runs before the services (architecture.md §4a).
# Build context: repository root (uv workspace). docker compose build migrations

FROM ghcr.io/astral-sh/uv:0.14 AS uv

FROM python:3.14-slim AS build
COPY --from=uv /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app

# 1) third-party dependencies only — cached until uv.lock changes.
#    --frozen: the image holds only part of the workspace, so the lock cannot be re-validated here;
#    CI checks it separately with `uv lock --check`.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-dev --no-install-workspace --package wse-pages-migrations

# 2) workspace packages, installed as regular (non-editable) wheels.
COPY uv.lock pyproject.toml ./
COPY libs ./libs
COPY db/wse_pages_migrations ./db/wse_pages_migrations
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable --package wse-pages-migrations

FROM python:3.14-slim
RUN useradd --create-home --uid 10001 app
COPY --from=build /app/.venv /app/.venv
COPY config /app/config
ENV PATH=/app/.venv/bin:$PATH \
    WSE_CONFIG_DIR=/app/config \
    PYTHONUNBUFFERED=1
USER app
WORKDIR /app
ENTRYPOINT ["python", "-m", "wse_pages_migrations"]
CMD ["up"]

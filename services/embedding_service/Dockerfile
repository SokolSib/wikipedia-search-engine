# syntax=docker/dockerfile:1
# embedding-service: long-lived gRPC service (course HW "Embedding Service"), port 50051,
# embedding.EmbeddingService/Embed + grpc.health.v1. Build context: repository root (uv workspace).
# docker compose build embedding-service
#
# torch is the CPU-only build (tool.uv.sources -> pytorch-cpu index); the model (model.name at model.revision from
# config/embedding-service.yaml) is downloaded at build time, so the container starts without network (D-go4-9 A).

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
    uv sync --frozen --no-dev --no-install-workspace --package wse-embedding-service

# 2) the pinned model into /app/hf (~90 MB, only the files sentence-transformers loads), right after the third-party
#    layer: it depends on uv.lock and config/embedding-service.yaml only, so code edits do not download it again.
COPY config/embedding-service.yaml /tmp/model.yaml
ENV HF_HOME=/app/hf \
    HF_HUB_DISABLE_TELEMETRY=1
RUN /app/.venv/bin/python -c "import yaml; from sentence_transformers import SentenceTransformer; \
m = yaml.safe_load(open('/tmp/model.yaml'))['model']; SentenceTransformer(m['name'], revision=m['revision'], device='cpu')"

# 3) workspace packages, installed as regular (non-editable) wheels.
COPY uv.lock pyproject.toml ./
COPY libs ./libs
COPY services/embedding_service ./services/embedding_service
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable --package wse-embedding-service

# 4) offline check of the cached model with the service's own code: the same name, revision and dimension.
COPY config/common.yaml config/embedding-service.yaml ./config/
ENV WSE_CONFIG_DIR=/app/config
RUN HF_HUB_OFFLINE=1 /app/.venv/bin/python -m wse_embedding_service download

FROM python:3.14-slim
RUN useradd --create-home --uid 10001 app
COPY --from=build /app/.venv /app/.venv
COPY --from=build --chown=app /app/hf /app/hf
COPY config /app/config
ENV PATH=/app/.venv/bin:$PATH \
    WSE_CONFIG_DIR=/app/config \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/app/hf \
    HF_HUB_OFFLINE=1 \
    HF_HUB_DISABLE_TELEMETRY=1
USER app
WORKDIR /app
EXPOSE 50051
# SIGTERM (docker stop): health NOT_SERVING, then in-flight calls get server.graceful_shutdown_s.
STOPSIGNAL SIGTERM
# Port from config/embedding-service.yaml (EMBEDDING_SERVICE__SERVER__PORT moves both). start-period: torch import + model load.
HEALTHCHECK --interval=10s --timeout=5s --start-period=60s --retries=3 \
    CMD ["python", "-m", "wse_embedding_service", "health"]
ENTRYPOINT ["python", "-m", "wse_embedding_service"]

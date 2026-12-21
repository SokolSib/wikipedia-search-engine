# syntax=docker/dockerfile:1
# embedding-service: долгоживущий gRPC-сервис (ДЗ курса "Embedding Service"), порт 50051,
# embedding.EmbeddingService/Embed + grpc.health.v1. Контекст сборки: корень репозитория (uv workspace).
# docker compose build embedding-service
#
# torch — CPU-only сборка (tool.uv.sources -> индекс pytorch-cpu); модель (model.name на model.revision из
# config/embedding-service.yaml) скачивается при сборке, поэтому контейнер стартует без сети (D-go4-9 A).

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
    uv sync --frozen --no-dev --no-install-workspace --package wse-embedding-service

# 2) запиненная модель в /app/hf (~90 MB, только файлы, которые загружает sentence-transformers), сразу после слоя
#    сторонних зависимостей: зависит только от uv.lock и config/embedding-service.yaml, поэтому правки кода не скачивают
#    её заново.
COPY config/embedding-service.yaml /tmp/model.yaml
ENV HF_HOME=/app/hf \
    HF_HUB_DISABLE_TELEMETRY=1
RUN /app/.venv/bin/python -c "import yaml; from sentence_transformers import SentenceTransformer; \
m = yaml.safe_load(open('/tmp/model.yaml'))['model']; SentenceTransformer(m['name'], revision=m['revision'], device='cpu')"

# 3) пакеты workspace, устанавливаются как обычные (не editable) wheel.
COPY uv.lock pyproject.toml ./
COPY libs ./libs
COPY services/embedding_service ./services/embedding_service
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable --package wse-embedding-service

# 4) офлайн-проверка закэшированной модели собственным кодом сервиса: те же имя, revision и размерность.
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
# SIGTERM (docker stop): health NOT_SERVING, затем незавершённым вызовам даётся server.graceful_shutdown_s.
STOPSIGNAL SIGTERM
# Порт из config/embedding-service.yaml (EMBEDDING_SERVICE__SERVER__PORT меняет оба). start-period: импорт torch +
# загрузка модели.
HEALTHCHECK --interval=10s --timeout=5s --start-period=60s --retries=3 \
    CMD ["python", "-m", "wse_embedding_service", "health"]
ENTRYPOINT ["python", "-m", "wse_embedding_service"]

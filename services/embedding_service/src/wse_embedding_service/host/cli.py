"""``python -m wse_embedding_service`` — запускает gRPC-сервер (долгоживущий контейнер в docker compose).

Команды:
  serve (по умолчанию)   загрузить модель, прогреть её, слушать ``server.port``
  health                 спросить запущенный сервер (``grpc.health.v1``); exit 0 при SERVING (docker HEALTHCHECK)
  embed TEXT             вызвать Embed у запущенного сервера и напечатать размер и норму вектора (ручная проверка)
  download               положить модель (``model.name`` на ``model.revision``) в кэш Hugging Face и выйти
                         (сборка Docker, CI): тогда при работе сервис обходится без сети (``HF_HUB_OFFLINE=1``)

Коды выхода: 0 — остановлен по SIGTERM или Ctrl+C после graceful shutdown; 1 — старт не удался (модель не найдена,
её размерность отличается от ``model.expected_dims``, порт занят), сервер не ответил (``health``, ``embed``) или
скачивание не удалось; 2 — ошибка конфигурации.
"""

from __future__ import annotations

import argparse
import logging
import math
import sys
from collections.abc import Sequence

import grpc
from wse_common.aio import run
from wse_common.logging import configure_logging
from wse_contracts.embedding import EMBED_METHOD, EmbedRequest, EmbedResponse
from wse_settings import ConfigError, load_settings, log_snapshot

from wse_embedding_service.api.grpc.health import check
from wse_embedding_service.domain.errors import EmbeddingServiceError
from wse_embedding_service.host.server import StartError, serve, terminate_event
from wse_embedding_service.host.settings import SERVICE_NAME, EmbeddingServiceSettings

_log = logging.getLogger("wse_embedding_service")
_CLIENT_TIMEOUT_S = 30.0
# Модули модели импортируют torch и sentence-transformers (секунды, сотни MB): их импортируют только ``serve``
# и ``download``, поэтому ``health`` (docker HEALTHCHECK каждые 10 s) и ``embed`` остаются лёгким gRPC-клиентом.


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m wse_embedding_service", description="gRPC embedding service")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("serve", help="run the server (default)")
    commands.add_parser("health", help="exit 0 when the running server is SERVING")
    embed = commands.add_parser("embed", help="call Embed on the running server")
    embed.add_argument("text")
    commands.add_parser("download", help="download the pinned model into the Hugging Face cache")
    args = parser.parse_args(argv)

    try:
        loaded = load_settings(SERVICE_NAME, EmbeddingServiceSettings)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    settings = loaded.settings
    target = f"{_client_host(settings.server.host)}:{settings.server.port}"
    if args.command == "health":
        return run(_health(target))
    if args.command == "embed":
        return run(_embed(target, args.text))

    configure_logging(settings.logging)
    if args.command == "download":
        return _download(settings)
    log_snapshot(_log, loaded)
    return _run_server(settings)


def _run_server(settings: EmbeddingServiceSettings) -> int:
    try:
        run(_serve(settings))
    except (EmbeddingServiceError, StartError, OSError, ValueError) as exc:  # ValueError: имя модели, transformers
        _log.error("embedding-service did not start: %s", exc)
        return 1
    except KeyboardInterrupt:
        return 0
    return 0


async def _serve(settings: EmbeddingServiceSettings) -> None:
    from wse_embedding_service.host.container import build_embedding_service  # noqa: PLC0415 - тяжёлый импорт, см. выше

    stop = terminate_event()  # до загрузки модели: SIGTERM во время загрузки не потеряется
    async with build_embedding_service(settings) as service:
        await serve(service, settings.server, stop)


def _client_host(listen_host: str) -> str:
    """Куда подключаются ``health`` и ``embed``: loopback для wildcard-адреса прослушивания, иначе сам адрес."""
    if listen_host in {"0.0.0.0", "::", "[::]"}:  # noqa: S104 - только сравнение, не bind
        return "127.0.0.1"
    return f"[{listen_host}]" if ":" in listen_host and not listen_host.startswith("[") else listen_host


def _download(settings: EmbeddingServiceSettings) -> int:
    from wse_embedding_service.host.container import model_options  # noqa: PLC0415 - тяжёлый импорт, см. выше
    from wse_embedding_service.integration.model.sentence_transformer_model import (  # noqa: PLC0415
        SentenceTransformerModel,
    )

    try:
        model = SentenceTransformerModel.load(model_options(settings))
    except (OSError, ValueError) as exc:  # ошибки сети и Hugging Face — подклассы OSError
        _log.error("model download failed: %s", exc)
        return 1
    model.close()
    if model.dims != settings.model.expected_dims:
        _log.error("%s returns %d dimensions, expected %d", model.name, model.dims, settings.model.expected_dims)
        return 1
    _log.info("model in cache", extra={"model": model.name, "revision": settings.model.revision, "dims": model.dims})
    return 0


async def _health(target: str) -> int:
    async with grpc.aio.insecure_channel(target) as channel:
        try:
            return 0 if await check(channel) else 1
        except grpc.aio.AioRpcError as exc:
            print(f"not serving: {exc.code().name}", file=sys.stderr)
            return 1


async def _embed(target: str, text: str) -> int:
    async with grpc.aio.insecure_channel(target) as channel:
        call = channel.unary_unary(
            EMBED_METHOD,
            request_serializer=EmbedRequest.SerializeToString,
            response_deserializer=EmbedResponse.FromString,
        )
        try:
            response: EmbedResponse = await call(EmbedRequest(text=text), timeout=_CLIENT_TIMEOUT_S)
        except grpc.aio.AioRpcError as exc:
            print(f"error: {exc.code().name}: {exc.details()}", file=sys.stderr)
            return 1
    vector = list(response.vector)
    norm = math.sqrt(math.fsum(value * value for value in vector))
    print(f"dims={len(vector)} norm={norm:.4f} head={[round(value, 4) for value in vector[:5]]}")
    return 0

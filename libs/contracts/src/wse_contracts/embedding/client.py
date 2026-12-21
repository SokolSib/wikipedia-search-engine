"""Клиент ``embedding.EmbeddingService/Embed``, общий для indexer и search-api (решение владельца D-go5-4 B).

Команда держит клиент сервиса рядом с его контрактом (``md-<domain>-shared`` ApiClient, architecture.md §2): одно
место для deadline, кодов статуса и опций канала. Вызывающие переводят ошибки ниже в свои доменные ошибки
в своём слое ``integration``, так что их бизнес-код gRPC не видит.

Без retry между сервисами (architecture.md §4 integration): у каждого вызова есть deadline, и падает он один раз.
embedding-service открывает порт только после загрузки и прогрева модели, поэтому "канал READY" означает
"векторы можно считать".
"""

from __future__ import annotations

import asyncio

import grpc

from wse_contracts.embedding import EMBED_METHOD, EmbedRequest, EmbedResponse

_MB = 1024 * 1024
# Сервис доступен, но сейчас ответить не может: вызывающий может повторить позже (503/504), сам запрос корректен.
# RESOURCE_EXHAUSTED выбрасывают и собственные лимиты сообщений клиента (ответ или запрос больше max_*_message_length).
# Ответ из 384 float — ~2 КБ, а вызывающие ограничивают текст (indexer embedding.max_chars, search-api query.max_len)
# с запасом до лимита 4 МБ, поэтому здесь это означает max_concurrent_rpcs сервера (перегрузка); снятие этих
# ограничений превратило бы постоянную ошибку в ошибку "повторите позже".
_UNAVAILABLE = frozenset({grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.CANCELLED, grpc.StatusCode.RESOURCE_EXHAUSTED})


class EmbeddingServiceError(Exception):
    """Базовый класс: для этого текста вектора нет."""


class EmbeddingServiceUnavailableError(EmbeddingServiceError):
    """Никто не слушает, сервис не успел подняться, перегружен или вызов отменён."""


class EmbeddingServiceTimeoutError(EmbeddingServiceUnavailableError):
    """Нет ответа в пределах deadline вызова."""


class EmbeddingServiceRejectedError(EmbeddingServiceError):
    """Сервис ответил ошибкой: текст некорректен (``INVALID_ARGUMENT``) или сервис упал (``INTERNAL``)."""


def open_channel(address: str, *, max_message_mb: int) -> grpc.aio.Channel:
    """Один канал на процесс (одно HTTP/2-соединение, переиспользуемое всеми вызовами); закрывает его вызывающий."""
    limit = max_message_mb * _MB
    return grpc.aio.insecure_channel(
        address,
        options=[
            ("grpc.max_receive_message_length", limit),
            ("grpc.max_send_message_length", limit),
            # Пока сервис загружает модель, переподключения идут с backoff (по умолчанию 1 с x1.6 до 120 с),
            # и wait_ready может пропустить уже поднявшийся сервис: повторять не реже чем раз в 5 с.
            ("grpc.initial_reconnect_backoff_ms", 1000),
            ("grpc.max_reconnect_backoff_ms", 5000),
        ],
    )


class EmbeddingServiceClient:
    def __init__(self, channel: grpc.aio.Channel, *, address: str, timeout_s: float) -> None:
        self._channel = channel
        self._address = address
        self._timeout_s = timeout_s
        self._embed = channel.unary_unary(
            EMBED_METHOD,
            request_serializer=EmbedRequest.SerializeToString,
            response_deserializer=EmbedResponse.FromString,
        )

    @property
    def address(self) -> str:
        return self._address

    async def wait_ready(self, timeout_s: float) -> None:
        """Ждёт, пока канал станет READY; ``EmbeddingServiceUnavailableError`` после ``timeout_s``."""
        try:
            await asyncio.wait_for(self._channel.channel_ready(), timeout=timeout_s)
        except grpc.aio.UsageError as exc:  # канал закрыт: только пока вызывающий завершается
            raise EmbeddingServiceUnavailableError(f"embedding-service channel to {self._address} is closed") from exc
        except TimeoutError as exc:
            raise EmbeddingServiceUnavailableError(
                f"embedding-service at {self._address} is not ready after {timeout_s:g} s"
            ) from exc

    async def embed(self, text: str) -> list[float]:
        try:
            response: EmbedResponse = await self._embed(EmbedRequest(text=text), timeout=self._timeout_s)
        except grpc.aio.AioRpcError as exc:
            message = f"embedding-service at {self._address}: {exc.code().name}: {exc.details()}"
            if exc.code() is grpc.StatusCode.DEADLINE_EXCEEDED:
                raise EmbeddingServiceTimeoutError(message) from exc
            if exc.code() in _UNAVAILABLE:
                raise EmbeddingServiceUnavailableError(message) from exc
            raise EmbeddingServiceRejectedError(message) from exc
        except grpc.aio.UsageError as exc:  # не ошибка RPC: запрос ещё выполняется после закрытия канала
            raise EmbeddingServiceUnavailableError(f"embedding-service channel to {self._address} is closed") from exc
        return list(response.vector)

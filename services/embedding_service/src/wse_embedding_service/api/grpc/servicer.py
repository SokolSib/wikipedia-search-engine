"""``embedding.EmbeddingService/Embed`` — контракт задания (``proto/embedding.proto``).

Обработчик регистрируется через ``grpc.method_handlers_generic_handler`` на сгенерированных сообщениях, а не
наследованием сгенерированного ``EmbeddingServiceServicer``: сгенерированный ``*_pb2_grpc.py`` без типов, а так слой
API остаётся проверенным mypy. Контракт на проводе тот же (сервис ``embedding.EmbeddingService``, метод ``Embed``).

Коды статусов: ``INVALID_ARGUMENT`` — пустой или слишком длинный текст; ``INTERNAL`` — сбой модели (подробности
в логе, клиент получает короткое сообщение); всё неожиданное — ``INTERNAL`` "internal error" (исключение только
в логе).
"""

from __future__ import annotations

import logging

import grpc
from wse_contracts.embedding import SERVICE_NAME, EmbedRequest, EmbedResponse

from wse_embedding_service.business.abstractions import TextEmbedder
from wse_embedding_service.domain.errors import InferenceError, InvalidTextError

_log = logging.getLogger(__name__)


class EmbeddingServicer:
    def __init__(self, embedder: TextEmbedder) -> None:
        self._embedder = embedder

    async def embed(
        self, request: EmbedRequest, context: grpc.aio.ServicerContext[EmbedRequest, EmbedResponse]
    ) -> EmbedResponse:
        try:
            embedding = await self._embedder.embed(request.text)
        except InvalidTextError as exc:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(exc))
        except InferenceError:
            _log.exception("inference failed", extra={"chars": len(request.text)})
            await context.abort(grpc.StatusCode.INTERNAL, "inference failed")
        except Exception:  # noqa: BLE001 - баг не должен дойти до клиента как "Unexpected <type>: <message>"
            _log.exception("embed failed", extra={"chars": len(request.text)})
            await context.abort(grpc.StatusCode.INTERNAL, "internal error")
        return EmbedResponse(vector=embedding.vector)


def embedding_handler(servicer: EmbeddingServicer) -> grpc.GenericRpcHandler:
    return grpc.method_handlers_generic_handler(
        SERVICE_NAME,
        {
            "Embed": grpc.unary_unary_rpc_method_handler(
                servicer.embed,
                request_deserializer=EmbedRequest.FromString,
                response_serializer=EmbedResponse.SerializeToString,
            )
        },
    )

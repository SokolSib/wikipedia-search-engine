"""``embedding.EmbeddingService/Embed`` — the contract of the assignment (``proto/embedding.proto``).

The handler is registered with ``grpc.method_handlers_generic_handler`` on the generated messages instead of
subclassing the generated ``EmbeddingServiceServicer``: the generated ``*_pb2_grpc.py`` has no types, this keeps the
API layer checked by mypy. The wire contract is the same (service ``embedding.EmbeddingService``, method ``Embed``).

Status codes: ``INVALID_ARGUMENT`` — empty or too long text; ``INTERNAL`` — the model failed (details in the log, the
client gets a short message); anything unexpected — ``INTERNAL`` "internal error" (the exception only in the log).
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
        except Exception:  # noqa: BLE001 - a bug must not reach the client as "Unexpected <type>: <message>"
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

"""gRPC-контракт ``embedding.EmbeddingService`` (``proto/embedding.proto``, задание курса).

``embedding_pb2*`` генерируются ``uv run poe proto`` и коммитятся (решение D5); CI перегенерирует их и падает при
любом расхождении (``poe proto-check``). Модуль реэкспортирует сообщения и именует RPC, чтобы вызывающий код не
зависел от имён сгенерированных модулей.
"""

from wse_contracts.embedding.embedding_pb2 import EmbedRequest, EmbedResponse

SERVICE_NAME = "embedding.EmbeddingService"
EMBED_METHOD = f"/{SERVICE_NAME}/Embed"
DEFAULT_PORT = 50051

__all__ = ["DEFAULT_PORT", "EMBED_METHOD", "SERVICE_NAME", "EmbedRequest", "EmbedResponse"]

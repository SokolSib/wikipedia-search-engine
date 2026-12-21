# wse-contracts — общие контракты сервисов

Аналог `md-<domain>-shared`: то, что читают несколько сервисов. Из рантайма — только `grpcio` и `protobuf` для
сгенерированного gRPC-кода; ни `wse_common`, ни `wse_settings`, ни клиентов БД и Elasticsearch.

Наполняется этапами, которые вводят контракт:

| Контракт | Этап |
|---|---|
| схема индекса `wiki_pages` — `wse_contracts.index_schema`: алиас, имена версий `wiki_pages_v<N>`, settings + mapping (`dynamic: strict`, анализатор, BM25) | go 2 (✅), go 4 (✅ `embedding`: `dense_vector` 384, `cosine`, `index_options` `hnsw` явно; `SCHEMA_VERSION` 2) |
| сгенерированный код `proto/embedding.proto` — `wse_contracts.embedding` (`embedding_pb2.py`, `.pyi`, `embedding_pb2_grpc.py`) + имена `SERVICE_NAME`, `EMBED_METHOD`; коммитится, `uv run poe proto` перегенерирует, CI сверяет `poe proto-check` (решение D5) | go 4 (✅) |

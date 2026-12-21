# wse-contracts — общие контракты сервисов

Аналог `md-<domain>-shared`: то, что читают несколько сервисов. Без зависимостей от рантайма.

Наполняется этапами, которые вводят контракт:

| Контракт | Этап |
|---|---|
| схема индекса `wiki_pages` — `wse_contracts.index_schema`: алиас, имена версий `wiki_pages_v<N>`, settings + mapping (`dynamic: strict`, анализатор, BM25) | go 2 (✅), go 4 (`embedding`) |
| сгенерированный код `proto/embedding.proto` (`*_pb2.py`, `*_pb2.pyi`, `*_pb2_grpc.py`) — коммитится, CI сверяет с `.proto` (решение D5) | go 4 |

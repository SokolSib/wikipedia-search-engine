# AGENTS.md — карта репозитория

Мини-поисковик по Википедии: crawler → PostgreSQL → indexer → Elasticsearch (BM25 + kNN), gRPC embedding-service,
search-api, React UI. Учебный проект курса «Поисковые системы»; каждый этап — отдельный PR.

## Стек

Python 3.14 · uv workspace (один `uv.lock`) · PostgreSQL 18 (psycopg 3 async, без ORM) · Elasticsearch 9.6 ·
FastAPI · gRPC (grpcio) · sentence-transformers `all-MiniLM-L6-v2` · pytest + pytest-asyncio · ruff · mypy strict ·
import-linter · Docker / docker-compose · GitHub Actions. Версии — `uv.lock`.

## Раскладка

| Путь | Что | Появляется |
|---|---|---|
| `libs/settings` (`wse_settings`) | загрузчик конфигурации: `config/common.yaml` → `config/<service>.yaml` → env, источник значения, CLI `show` | go 0 |
| `libs/common` (`wse_common`) | JSON-логи, `DbExecutor` / `UnitOfWork`, `SqlScriptReader`, `aio.run` | go 0 |
| `libs/contracts` (`wse_contracts`) | общие контракты: схема индекса `wiki_pages` (`index_schema`), gRPC-код `embedding` (генерируется из `proto/`, коммитится), общий клиент `embedding.client` (indexer и search-api) | go 2, go 4, go 5 |
| `proto/` · `scripts/proto.py` | `.proto` контракты; генерация в `libs/contracts` (`poe proto`, CI — `poe proto-check`) | go 4 |
| `db/wse_pages_migrations` | миграции БД страниц: `up / status / verify`, отдельное приложение | go 0 |
| `services/crawler` (`wse_crawler`) | обход Википедии в `pages`: BFS, лимиты, дедуп по canonical, возобновление; без слоя `api` (one-shot CLI) | go 1 |
| `services/indexer` (`wse_indexer`) | `pages` → title и body → `wiki_pages_v<N>` через `_bulk` → атомарное переключение алиаса `wiki_pages`; one-shot CLI | go 2 |
| `services/search_api` (`wse_search_api`) | `GET /search` (BM25 `multi_match`), `/semantic` (kNN, вектор запроса — embedding-service), `/hybrid` (RRF в коде), `/suggest` (подсказки UI), `/health`, `/ready`; FastAPI + uvicorn, слой `api`, без PostgreSQL | go 3, go 5, go 6 |
| `eval` (`wse_eval`) | золотой набор `queries.yaml` (v2) и метрики nDCG/MRR/Recall/P@K + латентность через HTTP search-api, `--endpoint search\|semantic\|hybrid` | go 3, go 5 |
| `services/embedding_service` (`wse_embedding_service`) | gRPC `Embed(text) -> vector` на all-MiniLM-L6-v2 (384), health, CLI `serve / health / embed / download`; единственный, кто знает модель | go 4 |
| `web/` | React UI: React 19, TypeScript, Vite, TanStack Query; слои `app → components → hooks → api, domain` (ESLint); конфиг `config/web.yaml` при сборке; nginx с `/api` → search-api; `npm run check`, `npm run e2e` | go 6 |
| `config/` | YAML всех сервисов (одна среда) | go 0 |
| `docs/tuning.md` · `docs/decisions.md` | реестр параметров · ADR | go 0 |
| `conftest.py` | маркер уровня по папке, цикл событий Windows, одноразовые БД | go 0 |

## Слои сервиса (проверяет `lint-imports`)

```
host → api → business → (data_access | integration) → domain
```

- `business` знает только протоколы (`abstractions.py`) и `domain`; реализации (`data_access.postgres`,
  `integration.<impl>`) собирает `host/container.py`.
- `domain` — без инфраструктурных импортов (psycopg, elasticsearch, fastapi, grpc, httpx).
- SQL — только в `data_access/postgres/scripts/{reading,writing}/*.sql`, читается `SqlScriptReader`.
- Транзакции — в business: `async with uow.transaction()`; DAO не делает commit.
- Новый сервис: раскомментировать шаблон контрактов в `pyproject.toml` (`[tool.importlinter]`), добавить пакет в
  `root_packages`, entry point `wse.settings` и `config/<service>.yaml` (каждый ключ схемы — явно), строку в
  `docs/tuning.md`, Dockerfile + сервис в `docker-compose.yml`, строку в эту таблицу.

## Команды

```bash
uv sync --all-packages                    # окружение
uv run poe check                          # всё, что проверяет CI (кроме docker build)
uv run poe quality                        # lock, proto-check, ruff, format, mypy, слои
uv run poe proto                          # перегенерировать wse_contracts.embedding из proto/embedding.proto
uv run poe unit                           # без инфраструктуры
uv run poe integration                    # нужен PostgreSQL (+ Elasticsearch) и PG_PASSWORD
uv run python -m wse_settings show --service migrations
uv run python -m wse_pages_migrations up | status | verify
uv run python -m wse_crawler [--seed URL]
uv run python -m wse_embedding_service [serve] | health | embed TEXT | download   # :50051; download — модель в кеш HF
uv run python -m wse_indexer               # нужен запущенный embedding-service
uv run python -m wse_search_api            # :8000; /semantic и /hybrid — нужен embedding-service; SEARCH_API__DEBUG__ALLOW_PARAM_OVERRIDES=true — параметры в запросе
uv run python -m wse_eval run --repeat 5 [--endpoint semantic]   # метрики против запущенного search-api
```

## Соглашения

- Код (имена, тексты логов и ошибок) и коммиты — по-английски (Conventional Commits); комментарии, docstring'и,
  README и `docs/` — по-русски (решение владельца 2026-12-21, D51: проверяющему так проще).
- Тест — в папке `unit/`, `integration/` или `e2e/` (маркер ставится по папке; вне их — ошибка сбора).
  Хелперы тестов сервиса — обычные модули в `services/<name>/tests/` (в `pythonpath` и `mypy_path`), не `conftest.py`;
  общие (фейковый gRPC embedding-сервер) — `libs/contracts/tests/embedding_server_fakes.py`.
- Конфигурация: значения — в `config/`, отличия сред (хосты, пароли) — env; секретов в репозитории нет.
- Всё влияющее на качество, скорость или нагрузку — параметр в `config/` + строка в `docs/tuning.md`.
- Миграции: `Mg<yyyyMMddHHmmss>_<Action>_<Object>`, плоско в `versions/`, применённые не правят, версия новой —
  новее всех применённых (иначе `out-of-order`).
- Отклонение от архитектуры — только решением владельца, с записью в `docs/decisions.md`.

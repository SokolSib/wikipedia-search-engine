# Wikipedia Search Engine

Full-text & semantic Wikipedia search engine: crawler → PostgreSQL → indexer → Elasticsearch (BM25 + kNN),
gRPC embedding service. Python, React.

Учебный проект курса «Поисковые системы» (Balun). Каждый этап — отдельный Pull Request.

## Архитектура

```
                    ┌──────────┐   HTML    ┌────────────┐
 en.wikipedia.org ─►│ crawler  │──────────►│ PostgreSQL │  источник истины (таблица pages)
                    └──────────┘           └─────┬──────┘
                                                 │ pages
                    ┌───────────────────┐  ┌─────▼──────┐  title, body, url, embedding
                    │ embedding-service │◄─┤  indexer   ├────────────────┐
                    │   gRPC, 384 dims  │  └────────────┘                ▼
                    └─────────▲─────────┘                       ┌───────────────┐
                              │ вектор запроса                  │ Elasticsearch │
                    ┌─────────┴─────────┐   BM25 / kNN          │  wiki_pages   │
      React UI ────►│    search-api     ├──────────────────────►└───────────────┘
                    │ /search /semantic │
                    └───────────────────┘
```

Ограничения курса: каждый сервис — отдельное приложение (свой Dockerfile, точка входа, конфигурация); HTML — только
в PostgreSQL; в Elasticsearch — только `id`, `title`, `body`, `url`, `embedding`; embeddings — только через
gRPC-сервис (встроенный inference ES запрещён).

Внутри сервиса — слои `host → api → business → (data_access | integration) → domain`, правило зависимостей
проверяет `import-linter`. Карта репозитория — [`AGENTS.md`](AGENTS.md), решения — [`docs/decisions.md`](docs/decisions.md).

## Состояние

| Этап | Что | Статус |
|---|---|---|
| go 0 | каркас: workspace, конфигурация, общая обвязка, миграции, CI | ✅ |
| ДЗ 1 | Web Crawler — [`services/crawler`](services/crawler/README.md) | ✅ |
| ДЗ 2 | Indexer — [`services/indexer`](services/indexer/README.md) | ✅ |
| ДЗ 3 | BM25 Search API | — |
| ДЗ 4 | Embedding Service | — |
| ДЗ 5 | Vector Search | — |
| UI | веб-интерфейс | — |

## Запуск локально

Нужны Python 3.14, [uv](https://docs.astral.sh/uv/) 0.14, PostgreSQL 18 и Elasticsearch 9.6
(или Docker, см. ниже).

```bash
uv sync --all-packages
export PG_PASSWORD=...                                  # пароль роли wiki
uv run python -m wse_pages_migrations up                # схема БД
uv run python -m wse_crawler                            # обход Википедии в pages (ДЗ 1)
uv run python -m wse_indexer                            # индекс wiki_pages в Elasticsearch (ДЗ 2)
uv run python -m wse_settings show --service crawler    # итоговая конфигурация и источник каждого значения
```

## Запуск в Docker

```bash
cp .env.example .env      # задать PG_PASSWORD
docker compose up -d      # postgres, elasticsearch, затем one-shot migrations, crawler и indexer
```

Compose публикует порты 5432 и 9200 — те же, что у локального портативного стека: перед `docker compose up`
остановите его (или поменяйте порты в `docker-compose.yml`).

## Конфигурация

«Consul в репозитории»: `config/common.yaml` → `config/<service>.yaml` → переменные окружения
`<SERVICE>__<SECTION>__<KEY>` (побеждает последнее). Неизвестный ключ или неверное значение — сервис не стартует
и называет файл и ключ. Секреты — только из окружения (`${PG_PASSWORD}`). Все параметры с диапазонами и тем, когда
они применяются, — в [`docs/tuning.md`](docs/tuning.md).

## Проверки

```bash
uv run poe check          # lock, ruff, mypy --strict, import-linter, unit, integration — как в CI
uv run poe unit           # без инфраструктуры
uv run poe integration    # PostgreSQL + Elasticsearch (PG_PASSWORD); каждый тест — в своей одноразовой БД
```

CI (GitHub Actions): статические проверки, unit + integration с PostgreSQL и Elasticsearch в service containers,
`docker compose build`.

## Лицензия

MIT

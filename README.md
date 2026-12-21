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
web (nginx) ─/api─►│    search-api     ├──────────────────────►└───────────────┘
                    │/search /semantic  │
                    │ /hybrid /suggest  │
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
| ДЗ 3 | BM25 Search API — [`services/search_api`](services/search_api/README.md), качество — [`eval`](eval/README.md) | ✅ |
| ДЗ 4 | Embedding Service — [`services/embedding_service`](services/embedding_service/README.md) | ✅ |
| ДЗ 5 | Vector Search — `/semantic` и гибрид `/hybrid` в [`services/search_api`](services/search_api/README.md), сравнение — ниже | ✅ |
| UI | веб-интерфейс — [`web`](web/README.md): три режима и сравнение, подсказки `/suggest` | ✅ |

## Запуск локально

Нужны Python 3.14, [uv](https://docs.astral.sh/uv/) 0.14, PostgreSQL 18 и Elasticsearch 9.6
(или Docker, см. ниже).

```bash
uv sync --all-packages
export PG_PASSWORD=...                                  # пароль роли wiki
uv run python -m wse_pages_migrations up                # схема БД
uv run python -m wse_crawler                            # обход Википедии в pages (ДЗ 1)
uv run python -m wse_embedding_service download         # модель в кеш Hugging Face (один раз, ~90 МБ)
uv run python -m wse_embedding_service                  # gRPC :50051, в отдельном терминале (ДЗ 4)
uv run python -m wse_indexer                            # индекс wiki_pages с векторами (ДЗ 2, ДЗ 4)
uv run python -m wse_search_api                         # GET http://localhost:8000/search?q=elasticsearch (ДЗ 3), /semantic (ДЗ 5)
uv run python -m wse_settings show --service crawler    # итоговая конфигурация и источник каждого значения
cd web && npm ci && npm run dev                         # UI на http://localhost:5173, /api -> :8000 (Node 22.22+, 24.15+ или 26)
```

## Запуск в Docker

```bash
cp .env.example .env      # задать PG_PASSWORD
docker compose up -d      # postgres, elasticsearch, embedding-service (:50051), затем one-shot migrations, crawler и indexer; search-api на :8000
                          # веб-интерфейс — http://localhost:8080
```

Compose публикует порты 5432, 9200, 50051, 8000 и 8080 — те же, что у локального стека и сервисов, запущенных через
`uv run`: перед `docker compose up` остановите их (или поменяйте порты в `docker-compose.yml`).

## API

`GET /search?q=distributed systems&from=0&size=10` → `{"hits":[{"title","url","score"}],"total","from","size"}` —
BM25 `multi_match` по `title^3`, `body^1` (+ `minimum_should_match: 75%` по итогам eval). `/health`, `/ready`, OpenAPI — `/docs`.
`GET /semantic?q=how search engines work&k=10` → `{"hits":[{"title","url","score"}]}` — вектор запроса от
embedding-service по gRPC, kNN Elasticsearch по полю `embedding` (`num_candidates` 100 для k = 10), score по убыванию.
`GET /hybrid?q=...&k=10` — тот же ответ, BM25 и kNN, слитые Reciprocal Rank Fusion (`rank_constant` 60).
`GET /suggest?q=apache l` → `{"articles":[{"title","url"}],"did_you_mean"}` — подсказки поля поиска в UI: статьи по
префиксу заголовка и исправление опечатки (`elasticsearh` → `elasticsearch`).
Коды ошибок и debug-режим — [`services/search_api/README.md`](services/search_api/README.md); метрики качества —
[журнал подбора](docs/tuning.md#журнал-подбора).

### Режимы: BM25 → kNN → гибрид

Те же три режима — вкладки веб-интерфейса («Ключевые слова», «По смыслу», «Гибрид») и вкладка «Сравнить» с местом
каждой статьи в трёх списках. Золотой набор `eval/queries.yaml` (25 запросов, v2), K = 10, 100 статей, локально
(задержка — на стороне клиента eval):

| Поиск | nDCG@10 | MRR@10 | Recall@10 | P@10 | P50 / P99 мс |
|---|---|---|---|---|---|
| BM25, запрос ДЗ | 0.786 | 0.893 | 0.767 | 0.380 | 7.9 / 55.9 |
| BM25 по умолчанию (`minimum_should_match` 75%) | 0.829 | 0.940 | 0.783 | 0.388 | 8.0 / 20.8 |
| kNN `/semantic` | 0.867 | 0.980 | 0.879 | 0.436 | 23.0 / 38.0 |
| гибрид `/hybrid` (RRF) | **0.882** | 0.980 | 0.870 | 0.432 | 38.5 / 65.4 |

kNN сильнее там, где слов запроса нет в статье или они искажены (опечатка `elasticsearh`, вопросы «как работает…»),
BM25 — на точных терминах и именах (`shard database`, `fork of elasticsearch`); гибрид берёт лучшее из обоих почти везде (кроме q12, q13, q18, q21, где
BM25-ветку тянет вниз `minimum_should_match` 75%). Цена
kNN — вектор запроса (+15 мс), гибрида — два запроса (+30 мс), всё в бюджете 200–300 мс. Разбор по запросам — в
[журнале подбора](docs/tuning.md#go-5--bm25-против-knn-и-гибрида-набор-v2).

gRPC `embedding.EmbeddingService/Embed(text) -> vector` (384 числа, длина 1) — [`proto/embedding.proto`](proto/embedding.proto),
коды ошибок и health — [`services/embedding_service/README.md`](services/embedding_service/README.md).

## Конфигурация

«Consul в репозитории»: `config/common.yaml` → `config/<service>.yaml` → переменные окружения
`<SERVICE>__<SECTION>__<KEY>` (побеждает последнее). Неизвестный ключ или неверное значение — сервис не стартует
и называет файл и ключ. Секреты — только из окружения (`${PG_PASSWORD}`). Все параметры с диапазонами и тем, когда
они применяются, — в [`docs/tuning.md`](docs/tuning.md).

## Проверки

```bash
uv run poe check          # lock, proto, ruff, mypy --strict, import-linter, unit, integration — как в CI
uv run poe unit           # без инфраструктуры
uv run poe integration    # PostgreSQL + Elasticsearch (PG_PASSWORD) и модель в кеше HF; каждый тест — в своей одноразовой БД
```

```bash
cd web && npm run check   # tsc, ESLint (и правила слоёв), Prettier, Vitest, сборка
cd web && npm run e2e     # Playwright, Chromium; search-api подменён в браузере
```

CI (GitHub Actions): статические проверки, unit + integration с PostgreSQL и Elasticsearch в service containers,
job `web` (`npm run check` + e2e), `docker compose build` и смоук стека: `docker compose up -d web` и
[`scripts/compose-smoke.sh`](scripts/compose-smoke.sh) — UI и `/api` через nginx (без crawler и indexer).

## Лицензия

MIT

# Wikipedia Search Engine

Full-text & semantic Wikipedia search engine: crawler → PostgreSQL → indexer → Elasticsearch (BM25 + kNN),
gRPC embedding service. Python, React.

Учебный проект курса «Поисковые системы» (Balun). Каждый этап — отдельный Pull Request.

> **Преподавателю:** коротко, как проверить каждое ДЗ, — раздел [«Как проверить ДЗ»](#как-проверить-дз);
> PR по одному на ДЗ — [#2–#6](https://github.com/SokolSib/wikipedia-search-engine/pulls?q=is%3Apr+is%3Aclosed),
> в описании каждого — что сделано и как проверить.

## Архитектура

```mermaid
flowchart LR
    wiki([en.wikipedia.org]) -->|HTML, BFS| crawler
    subgraph ingest[Загрузка: запускаются один раз]
        crawler[crawler<br/>ДЗ 1] -->|pages| pg[(PostgreSQL<br/>источник истины)]
        pg -->|pages| indexer[indexer<br/>ДЗ 2, ДЗ 4]
    end
    indexer <-->|gRPC Embed| emb[embedding-service<br/>all-MiniLM-L6-v2, 384<br/>ДЗ 4]
    indexer -->|_bulk: id, url, title, body, embedding| es[(Elasticsearch<br/>алиас wiki_pages)]
    subgraph serve[Поиск: работают постоянно]
        web[web: React + nginx<br/>:8080] -->|/api| api[search-api :8000<br/>/search ДЗ 3<br/>/semantic ДЗ 5<br/>/hybrid /suggest]
    end
    api -->|BM25 multi_match / kNN| es
    api <-->|gRPC Embed: вектор запроса| emb
```

Ограничения курса: каждый сервис — отдельное приложение (свой Dockerfile, точка входа `__main__.py` вместо
`main.go`, конфигурация); HTML — только в PostgreSQL; в Elasticsearch — только `id`, `title`, `body`, `url`,
`embedding`; embeddings — только через gRPC-сервис (встроенный inference ES запрещён).

### Как проходит запрос `/semantic` и `/hybrid`

```mermaid
sequenceDiagram
    actor U as Пользователь
    participant W as web (nginx)
    participant A as search-api
    participant E as embedding-service
    participant S as Elasticsearch
    U->>W: GET /api/semantic?q=how search engines work&k=10
    W->>A: GET /semantic?q=...&k=10
    A->>E: Embed(text) по gRPC
    E-->>A: vector[384]
    A->>S: knn: field embedding, k 10, num_candidates 100
    S-->>A: hits по убыванию score
    A-->>U: {"hits":[{title, url, score}]}
    Note over A,S: /hybrid: параллельно BM25 (multi_match title^3, body^1) и kNN,<br/>слияние Reciprocal Rank Fusion в search-api
```

### Индекс без простоя

```mermaid
flowchart LR
    run[запуск indexer] --> build[строит wiki_pages_v N+1<br/>bulk + векторы] --> check{ошибки bulk, count,<br/>схема, статус green}
    check -->|всё в порядке| switch[один запрос _aliases:<br/>wiki_pages → v N+1] --> clean[удаляет версии старше<br/>предыдущей]
    check -->|ошибка| drop[удаляет v N+1,<br/>алиас не трогает]
```

### Слои внутри сервиса

```mermaid
flowchart TB
    host[host: CLI, сборка зависимостей, конфигурация] --> api[api: HTTP / gRPC]
    api --> business[business: логика, только абстракции]
    business --> da[data_access: PostgreSQL]
    business --> integ[integration: Elasticsearch, Википедия, gRPC]
    da --> domain[domain: модели без инфраструктуры]
    integ --> domain
```

Правило зависимостей (верхний слой видит только нижние, `business` — только абстракции) проверяет `import-linter`
в CI. Карта репозитория — [`AGENTS.md`](AGENTS.md), решения с обоснованием — [`docs/decisions.md`](docs/decisions.md),
все параметры и журнал подбора — [`docs/tuning.md`](docs/tuning.md).

## Состояние

Нумерация: ДЗ 1–5 здесь и в PR — как в PDF курса; в общем тексте задания это «Домашнее задание №2–№6»
(ДЗ 1 = №2 Web Crawler, ДЗ 2 = №3 Indexer, ДЗ 3 = №4 BM25 Search API, ДЗ 4 = №5 Embedding Service,
ДЗ 5 = №6 Vector Search).

| Этап | Что | PR | Статус |
|---|---|---|---|
| каркас | workspace, конфигурация, общая обвязка, миграции, CI | [#1](https://github.com/SokolSib/wikipedia-search-engine/pull/1) | ✅ |
| ДЗ 1 | Web Crawler — [`services/crawler`](services/crawler/README.md) | [#2](https://github.com/SokolSib/wikipedia-search-engine/pull/2) | ✅ |
| ДЗ 2 | Indexer — [`services/indexer`](services/indexer/README.md) | [#3](https://github.com/SokolSib/wikipedia-search-engine/pull/3) | ✅ |
| ДЗ 3 | BM25 Search API — [`services/search_api`](services/search_api/README.md), качество — [`eval`](eval/README.md) | [#4](https://github.com/SokolSib/wikipedia-search-engine/pull/4) | ✅ |
| ДЗ 4 | Embedding Service — [`services/embedding_service`](services/embedding_service/README.md) | [#5](https://github.com/SokolSib/wikipedia-search-engine/pull/5) | ✅ |
| ДЗ 5 | Vector Search — `/semantic` и гибрид `/hybrid` в [`services/search_api`](services/search_api/README.md) | [#6](https://github.com/SokolSib/wikipedia-search-engine/pull/6) | ✅ |
| UI | веб-интерфейс — [`web`](web/README.md): три режима и сравнение, подсказки `/suggest` | [#7](https://github.com/SokolSib/wikipedia-search-engine/pull/7) | ✅ |

![Веб-интерфейс: сравнение трёх режимов](docs/images/ui-compare.png)

## Как проверить ДЗ

Самый короткий путь — Docker (нужен только он):

```bash
cp .env.example .env               # задать PG_PASSWORD (любой)
docker compose up -d               # первый запуск: crawler (~1 мин, 100 страниц) и indexer работают один раз
docker compose wait indexer        # дождаться индекса (или: docker compose logs -f indexer)
```

Дальше — http://localhost:8080 (UI) или запросы ниже. Все порты слушают только `127.0.0.1`.

| ДЗ | Критерий приёмки | Где в коде | Как убедиться |
|---|---|---|---|
| 1 | таблица `pages`, `url UNIQUE` | [`Mg20261221120000_CreateTable_Pages.sql`](db/wse_pages_migrations/src/wse_pages_migrations/versions/scripts/Mg20261221120000_CreateTable_Pages.sql) | `docker compose exec postgres psql -U wiki -d wiki -c '\d pages'` |
| 1 | BFS от `/wiki/Elasticsearch`, `maxDepth 2`, `maxPages 100`, без дублей и зацикливания | [`crawler_service.py`](services/crawler/src/wse_crawler/business/crawl/crawler_service.py), [`url_normalizer.py`](services/crawler/src/wse_crawler/business/crawl/url_normalizer.py), [`config/crawler.yaml`](config/crawler.yaml) | `select count(*), count(distinct url) from pages` → `100, 100`; тесты `test_crawler_service.py`, `test_crawler_postgres.py`; повторный запуск — 0 запросов статей |
| 2 | title из `h1#firstHeading`, body без тегов/`script`/`style` одной строкой | [`html_extractor.py`](services/indexer/src/wse_indexer/business/index/html_extractor.py) | `test_indexer_html_extractor.py`; `curl 'localhost:9200/wiki_pages/_search?q=title:Elasticsearch&size=1'` |
| 2 | индекс создаётся сам, `_bulk`, повторный запуск без ошибок | [`indexer_service.py`](services/indexer/src/wse_indexer/business/index/indexer_service.py), [`index_schema.py`](libs/contracts/src/wse_contracts/index_schema.py) | `docker compose run --rm --no-deps indexer` ещё раз → алиас `wiki_pages` переехал на новую версию; `test_indexer_postgres_elasticsearch.py` |
| 3 | `GET /search?q&from&size`, `multi_match` `title^3` `body^1`, сортировка по score, пагинация | [`query_builder.py`](services/search_api/src/wse_search_api/business/search/query_builder.py), [`config/search-api.yaml`](config/search-api.yaml) | `curl 'localhost:8000/search?q=elasticsearch&from=0&size=10'`; title весомее body — `test_search_api_elasticsearch.py` (пример «Random article» из задания) |
| 4 | gRPC `Embed(text) → vector`, all-MiniLM-L6-v2, 384 | [`proto/embedding.proto`](proto/embedding.proto), [`servicer.py`](services/embedding_service/src/wse_embedding_service/api/grpc/servicer.py) | `test_embedding_grpc.py`; `curl 'localhost:9200/wiki_pages/_count?q=_exists_:embedding'` → 100 |
| 4 | indexer получает вектор по gRPC, `dense_vector 384 cosine` | [`index_schema.py`](libs/contracts/src/wse_contracts/index_schema.py), [`wse_contracts.embedding.client`](libs/contracts/src/wse_contracts/embedding/client.py) | `curl localhost:9200/wiki_pages/_mapping`; import-linter запрещает indexer'у модель и ML-библиотеки |
| 5 | `GET /semantic?q&k`: вектор запроса по gRPC → kNN → score по убыванию | [`semantic_service.py`](services/search_api/src/wse_search_api/business/semantic/semantic_service.py), [`knn_query_builder.py`](services/search_api/src/wse_search_api/business/semantic/knn_query_builder.py) | `curl 'localhost:8000/semantic?q=how%20search%20engines%20work&k=10'` → Search engine, Information retrieval, Elasticsearch, Apache Lucene в топ-10 |

Почему сделано так, а не иначе, — [`docs/decisions.md`](docs/decisions.md) (номер решения стоит и в комментариях
кода); отступления от текста задания: ответ `/search` дополнен полями `total`, `from`, `size` (D31), по умолчанию
включён `minimum_should_match: 75%` по итогам eval (D33; запрос ровно из задания — `?minimum_should_match=` при
`SEARCH_API__DEBUG__ALLOW_PARAM_OVERRIDES=true`), индекс — версии `wiki_pages_v<N>` за алиасом `wiki_pages` (D24).

## Запуск локально

Нужны Python 3.14, [uv](https://docs.astral.sh/uv/) 0.14, PostgreSQL 18 и Elasticsearch 9.6
(или только Docker — см. [«Как проверить ДЗ»](#как-проверить-дз)). Подготовка один раз:

```sql
-- PostgreSQL, под суперпользователем; CREATEDB нужен интеграционным тестам (каждый тест — в своей одноразовой БД)
CREATE ROLE wiki LOGIN CREATEDB PASSWORD '...';
CREATE DATABASE wiki OWNER wiki;
```

Elasticsearch — один узел без security на `127.0.0.1:9200` (`discovery.type: single-node`,
`xpack.security.enabled: false`, `network.host: 127.0.0.1`), как в `docker-compose.yml` и CI.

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
docker compose wait indexer   # первый запуск ~1–2 мин; до конца индексации поиск отвечает 503 index_unavailable
                          # веб-интерфейс — http://localhost:8080
```

Compose публикует порты 5432, 9200, 50051, 8000 и 8080 только на `127.0.0.1` — те же, что у локального стека и сервисов, запущенных через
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
uv run poe check          # Python-часть CI: lock, proto, ruff, mypy --strict, import-linter, unit, integration
uv run poe unit           # без инфраструктуры
uv run poe integration    # PostgreSQL + Elasticsearch (PG_PASSWORD) и модель в кеше HF; каждый тест — в своей одноразовой БД
```

```bash
cd web && npm run check   # tsc, ESLint (и правила слоёв), Prettier, Vitest, сборка
cd web && npm run e2e     # Playwright, Chromium; search-api подменён в браузере
```

CI (GitHub Actions): статические проверки, unit + integration с PostgreSQL и Elasticsearch в service containers,
job `web` (`npm run check` + e2e), `docker compose build` и смоук стека: `docker compose up -d --wait web embedding-service`
и [`scripts/compose-smoke.sh`](scripts/compose-smoke.sh) — UI и `/api` через nginx, `/api/ready` видит Elasticsearch и
embedding-service (без crawler и indexer).

## Лицензия

MIT

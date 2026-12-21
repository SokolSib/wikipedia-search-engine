# Реестр параметров

Канон всех настраиваемых значений (RULES §7.2). Параметр живёт в `config/<service>.yaml` (или `config/common.yaml`)
и в схеме сервиса с диапазоном. Переопределение без правки файлов — env `<SERVICE>__<SECTION>__<KEY>`
(`SEARCH_API__BM25__TITLE_BOOST=5`). Итоговое значение и его источник: `uv run python -m wse_settings show --service <name>`.

**Когда применяется:** `run` — на лету · `restart` — перезапуск сервиса · `reindex` — новый индекс `wiki_pages_v<N>` и
переключение алиаса · `recrawl` — повторный обход.
**Статус:** ✅ реализован (есть в `config/` и схеме) · 📋 план (стартовое предложение; значение утверждается на анализе этапа).
Подбор значений по умолчанию — по метрикам eval (с go 3): nDCG@10, MRR, Recall@10, Precision@10 — смотрим вместе;
журнал подбора — в конце файла.

## Общие (`config/common.yaml`) — go 0

Каждый сервис получает только секции, которые объявляет его схема. Env — с префиксом сервиса:
`MIGRATIONS__POSTGRES__HOST`, `SEARCH_API__ELASTICSEARCH__URL`.

| Ключ | По умолчанию | Диапазон | Когда | На что влияет | Статус |
|---|---|---|---|---|---|
| `postgres.host` / `port` | `localhost` / 5432 | порт 1–65535 | restart | адрес PG; в compose — `postgres` | ✅ |
| `postgres.database` / `user` | `wiki` / `wiki` | непустые | restart | | ✅ |
| `postgres.password` | `${PG_PASSWORD}` | — | restart | секрет только из окружения | ✅ |
| `postgres.pool_min_size` / `pool_max_size` | 1 / 5 | 1–50 | restart | число соединений пула | ✅ |
| `postgres.connect_timeout_s` | 5 | 1–60 | restart | таймаут подключения и ожидания соединения из пула | ✅ |
| `postgres.statement_timeout_ms` | 30000 | 100–600000 | restart | обрыв зависших запросов | ✅ |
| `postgres.slow_query_ms` | 500 | 0–60000 (0 — выкл.) | restart | порог лога медленных запросов | ✅ |
| `elasticsearch.url` | `http://localhost:9200` | `http(s)://…` | restart | адрес ES | ✅ |
| `elasticsearch.request_timeout_s` | 10 | 1–120 | restart | таймаут запросов к ES | ✅ |
| `logging.level` | `INFO` | `DEBUG`…`ERROR` | restart | | ✅ |
| `logging.format` | `json` | `json` / `text` | restart | `text` — читать глазами локально | ✅ |

## Миграции (`config/migrations.yaml`) — go 0

| Ключ | По умолчанию | Диапазон | Когда | На что влияет | Статус |
|---|---|---|---|---|---|
| `migrations.lock_timeout_s` | 60 | 1–600 | run | сколько ждать параллельный прогон, держащий advisory lock | ✅ |

## Crawler (`config/crawler.yaml`) — go 1

Env: `CRAWLER__<SECTION>__<KEY>`. Значения утверждены владельцем на анализе go 1.

| Ключ | По умолчанию | Диапазон | Когда | На что влияет | Статус |
|---|---|---|---|---|---|
| `crawl.seed_url` | `https://en.wikipedia.org/wiki/Elasticsearch` | `https://`, хост = `allowed_host` | run | стартовая страница (ДЗ); CLI `--seed` перекрывает | ✅ |
| `crawl.max_depth` | 2 | 0–10 | run | глубина BFS (ДЗ), seed = 0; ссылки страниц этой глубины не извлекаются | ✅ |
| `crawl.max_pages` | 100 | 1–100 000 | run | лимит строк в `pages` (ДЗ); возобновлённый обход докачивает до того же числа | ✅ |
| `crawl.allowed_host` | `en.wikipedia.org` | непустой | run | не уходить на другие языки и сайты | ✅ |
| `crawl.excluded_namespaces` | `Special, File, Help, Talk, User, Wikipedia, Template, Category, Portal, Draft, Module, MediaWiki, TimedText, Image, Media, Project, WP, CAT` | список | run | только статьи; все `<NS> talk` — правилом в коде | ✅ |
| `crawl.content_selector` | `#mw-content-text` | CSS | run | откуда брать ссылки (тело статьи, без меню и подвала) | ✅ |
| `http.concurrency` | 4 | 1–16 | run | параллельные загрузки; лимит RPS ограничивает сильнее | ✅ |
| `http.rate_limit_rps` | 2 | 0.1–20 | run | вежливость: стартов запросов в секунду на всех воркеров; 100 страниц ≈ 50 с | ✅ |
| `http.request_timeout_s` | 10 | 1–120 | run | таймаут HTTP (connect/read/write/pool) | ✅ |
| `http.max_retries` | 3 | 0–10 | run | ретраи только 429 / 5xx / сеть | ✅ |
| `http.backoff_base_s` | 0.5 | 0.1–10, ≤ `max_backoff_s` | run | экспоненциальный backoff с джиттером | ✅ |
| `http.max_backoff_s` | 30 | 1–300 | run | потолок backoff и `Retry-After` | ✅ |
| `http.max_redirects` | 5 | 0–20 | run | HTTP-редиректы (регистр заголовка → 301) | ✅ |
| `http.user_agent` | `wikipedia-search-engine/0.1.0 (+https://github.com/SokolSib/wikipedia-search-engine)` | непустой | run | политика Wikimedia; код дописывает `httpx/<версия>` | ✅ |
| `http.respect_robots` | true | bool | run | robots.txt (RFC 9309); `false` — только для локальных стабов | ✅ |
| `http.max_html_bytes` | 5 242 880 | 64 KiB–50 MiB | run | защита от гигантских ответов (поток обрывается) | ✅ |

## Indexer (`config/indexer.yaml`) — go 2, go 4

| Ключ | По умолчанию | Когда | Зачем | Статус |
|---|---|---|---|---|
| `index.alias` | `wiki_pages` | reindex | имя из ДЗ; физический индекс `wiki_pages_v<N>` | 📋 |
| `index.analyzer` | `english` | reindex | стемминг и стоп-слова | 📋 |
| `index.synonyms` | список пар (`ES, Elasticsearch`; `IR, information retrieval`; …) | reindex | синонимы в анализаторе (конвейер BM25 из вводного урока: регистр → токены → опечатки → синонимы); набор и место (индексация или запрос) — решить на go 2 по eval | 📋 |
| `index.bm25_k1` / `bm25_b` | 1.2 / 0.75 | reindex | насыщение TF / нормализация по длине | 📋 |
| `index.title_bm25_b` | 0.75 → подобрать | reindex | своя similarity для короткого поля | 📋 |
| `index.shards` / `replicas` | 1 / 0 | reindex | single-node | 📋 |
| `bulk.batch_docs` / `max_bytes` | 200 / 10 MB | run | размер `_bulk` | 📋 |
| `bulk.refresh_interval_during_load` | `-1` → `1s` | run | ускорение заливки | 📋 |
| `read.batch_size` | 500 | run | чтение `pages` порциями | 📋 |
| `body.exclude_selectors` | `.reference, .reflist, .navbox, .infobox, .mw-editsection, .hatnote, table, style, script, sup.reference` | reindex | чистота body | 📋 |
| `body.max_chars` | без лимита | reindex | | 📋 |
| `embedding.text_template` (go 4) | `title + ". " + первые N символов body` | reindex | что векторизуем | 📋 |
| `embedding.input_max_chars` (go 4) | ≈ 1000 | reindex | модель режет по `max_seq_length` | 📋 |
| `embedding.batch_size` / `grpc_timeout_s` (go 4) | 32 / 10 | run | | 📋 |
| `vectors.index_type` (go 4) | `hnsw` или `int8_hnsw` | reindex | ES 9.6 по умолчанию сжимает (`bbq_hnsw` для dims ≥ 384) — выбрать явно | 📋 |
| `vectors.hnsw_m` / `hnsw_ef_construction` (go 4) | 16 / 100 | reindex | качество графа против скорости | 📋 |
| `chunk.size_chars` / `overlap_chars` (go 4) | 600 / 100 | reindex | чанкинг (вводный урок, урок 6) — решить по eval | 📋 |

## Search API (`config/search-api.yaml`) — go 3, go 5

| Ключ | По умолчанию | Когда | Зачем | Статус |
|---|---|---|---|---|
| `bm25.title_boost` / `body_boost` | 3 / 1 | run | `title^3`, `body^1` (ДЗ) | 📋 |
| `bm25.multi_match_type` | `best_fields` | run | логика объединения полей | 📋 |
| `bm25.tie_breaker` | 0.3 | run | вклад второстепенных полей | 📋 |
| `bm25.operator` / `minimum_should_match` | `or` / `75%` | run | точность против полноты | 📋 |
| `bm25.fuzziness` | `AUTO` | run | опечатки | 📋 |
| `bm25.phrase_boost` | 2 | run | точная фраза в title выше | 📋 |
| `paging.default_size` / `max_size` | 10 / 50 | run | пагинация (ДЗ) | 📋 |
| `paging.max_from_plus_size` | 10000 | run | предел `max_result_window` → 400 | 📋 |
| `query.max_len` | 256 | run | валидация (урок 4) | 📋 |
| `highlight.fragment_size` / `number_of_fragments` | 150 / 1 | run | сниппеты для UI | 📋 |
| `elasticsearch.search_timeout_ms` | 500 | run | SLA ~200 мс + запас | 📋 |
| `cache.ttl_s` | 0 (выкл.) | run | кеш ответов (урок 4) | 📋 |
| `debug.allow_param_overrides` | false | restart | параметры в запросе и `explain` — только отладка и eval | 📋 |
| `knn.default_k` / `max_k` (go 5) | 10 / 50 | run | размер выдачи (ДЗ) | 📋 |
| `knn.num_candidates` (go 5) | `max(100, k*10)` | run | качество ANN против скорости | 📋 |
| `knn.min_score` (go 5) | 0 (выкл.) | run | отсечь нерелевантное | 📋 |
| `embedding.query_timeout_ms` (go 5) | 300 | run | бюджет на вектор запроса | 📋 |
| `hybrid.mode` (бонус) | `rrf` | run | `rrf` / `linear` | 📋 |
| `hybrid.rrf_rank_constant` / `rrf_window` (бонус) | 60 / 50 | run | RRF (урок 6) | 📋 |
| `hybrid.alpha` / `alpha_short` / `alpha_long` / `short_query_tokens` (бонус) | 0.5 / 0.8 / 0.3 / 2 | run | динамическая альфа (вводный урок) | 📋 |

## Embedding Service (`config/embedding-service.yaml`) — go 4

| Ключ | По умолчанию | Когда | Зачем | Статус |
|---|---|---|---|---|
| `model.name` | `sentence-transformers/all-MiniLM-L6-v2` | reindex | смена модели = новая размерность и переиндексация | 📋 |
| `model.expected_dims` | 384 | restart | проверка при старте: модель ↔ mapping | 📋 |
| `model.normalize` | true | reindex | L2 (cosine = dot) | 📋 |
| `model.max_seq_length` | 256 | reindex | граница обрезки входа | 📋 |
| `model.device` | `cpu` | restart | | 📋 |
| `server.max_batch` | 64 | run | | 📋 |
| `server.grpc_max_workers` / `grpc_max_message_mb` | 4 / 8 | restart | | 📋 |
| `server.warmup_on_start` | true | restart | первый запрос без загрузки модели | 📋 |

## Web (`VITE_*`) — go 6

`API_BASE_URL`, `DEFAULT_PAGE_SIZE`, `SEARCH_DEBOUNCE_MS` (300), режим по умолчанию (`bm25` / `semantic` / `hybrid`). 📋

## Журнал подбора

| Дата | Параметр | Было → стало | Метрики eval (nDCG@10 / MRR / Recall@10 / Precision@10) | Этап |
|---|---|---|---|---|
| — | — | — | eval появится в go 3 | — |

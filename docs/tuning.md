# Реестр параметров

Канон всех настраиваемых значений (RULES §7.2). Параметр живёт в `config/<service>.yaml` (или `config/common.yaml`)
и в схеме сервиса с диапазоном. Переопределение без правки файлов — env `<SERVICE>__<SECTION>__<KEY>`
(`SEARCH_API__BM25__TITLE_BOOST=5`). Итоговое значение и его источник: `uv run python -m wse_settings show --service <name>`.

**Когда применяется:** `run` — на лету · `restart` — перезапуск сервиса · `reindex` — новый индекс `wiki_pages_v<N>` и
переключение алиаса · `recrawl` — повторный обход.
**Статус:** ✅ реализован (есть в `config/` и схеме) · 📋 план (стартовое предложение; значение утверждается на анализе этапа) · ❌ решено не делать (ссылка на решение).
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

Env: `INDEXER__<SECTION>__<KEY>`. Значения go 2 утверждены владельцем на анализе (анализатор и очистка body — по
решению владельца, не по рекомендации: D24, D25). Кандидаты на eval go 3 отмечены 🔬.

| Ключ | По умолчанию | Диапазон | Когда | На что влияет | Статус |
|---|---|---|---|---|---|
| `index.alias` | `wiki_pages` | `[a-z0-9][a-z0-9_-]*` | reindex | имя из ДЗ — то, что ищут клиенты; физический индекс `wiki_pages_v<N>` | ✅ |
| `index.keep_previous` | 1 | 0–5 | run | сколько прошлых версий хранить для отката | ✅ |
| `index.analyzer` | `standard` | `standard` / `english` | reindex | `english` — свой `wse_text`: стемминг и стоп-слова 🔬 | ✅ |
| `index.synonyms` | `[]` | список «`a, b`» (Solr) | reindex | фильтр синонимов в `wse_text` (после `lowercase`); набор — по eval 🔬 | ✅ |
| `index.bm25_k1` / `bm25_b` | 1.2 / 0.75 | 0–3 / 0–1 | reindex | насыщение TF / нормализация по длине (`body`) 🔬 | ✅ |
| `index.title_bm25_b` | 0.75 | 0–1 | reindex | своя similarity для короткого `title` 🔬 | ✅ |
| `index.shards` / `replicas` | 1 / 0 | 1–8 / 0–2 | reindex | single-node: реплика держала бы индекс в yellow | ✅ |
| `index.refresh_interval` | `1s` | `-1` / `N(ms\|s\|m)` | reindex | значение после заливки | ✅ |
| `index.wait_for_status` | `green` | `yellow` / `green` | run | статус, без которого алиас не переключается | ✅ |
| `index.ready_timeout_s` | 30 | 1–600 | run | сколько ждать этот статус | ✅ |
| `bulk.batch_docs` | 50 | 1–5000 | run | документов в одном `_bulk`; на 100 страницах — 2 запроса | ✅ |
| `bulk.max_bytes` | 10 MiB | 1–100 MiB | run | запрос больше — клиент делит его сам | ✅ |
| `bulk.max_retries` / `initial_backoff_s` / `max_backoff_s` | 3 / 2 / 60 | 0–10 / 0.1–30 / 1–600 | run | ретраи только `429` (back-pressure ES) | ✅ |
| `bulk.max_failed_docs` | 0 | ≥ 0 | run | больше ошибок — новый индекс удаляется, алиас не трогается | ✅ |
| `bulk.refresh_interval_during_load` | `-1` | как `refresh_interval` | run | без refresh во время заливки | ✅ |
| `bulk.request_timeout_s` | `60` | (0; 600] | run | таймаут `_bulk`, смены настроек и `refresh`; лёгкие вызовы — `elasticsearch.request_timeout_s` | ✅ |
| `read.batch_size` | 100 | 1–10 000 | run | страниц из PG за раз (HTML в памяти) | ✅ |
| `body.content_selector` | `#mw-content-text` | CSS | reindex | откуда брать body (статья без меню и подвала) | ✅ |
| `body.exclude_selectors` | `script, style` | список CSS | reindex | что вырезать; вариант «служебное» (сноски, литература, навбоксы — `.mw-editsection, sup.reference, .mw-cite-backlink, .mw-references-wrap, .reflist, .refbegin, .navbox, .sidebar, .navigation-not-searchable, .hatnote, .portalbox, .metadata, .ambox, .side-box, .sistersitebox, .noprint, .authority-control, .printfooter, .shortdescription, .catlinks`) 🔬 | ✅ |
| `body.exclude_sections` | `[]` | заголовки h2 | reindex | разделы целиком до следующего h2; кандидат `See also, References, External links, Further reading, Notes, Bibliography, Sources` 🔬 | ✅ |
| `body.max_chars` | 0 (без лимита) | 0–10 000 000 | reindex | обрезка по границе слова | ✅ |

Ключи go 4 — по решениям D35–D39 (владелец, по рекомендациям). Смена `embedding.text_source`/`max_chars` и
`vectors.*` применяется переиндексацией.

| Ключ (go 4) | По умолчанию | Диапазон | Когда | На что влияет | Статус |
|---|---|---|---|---|---|
| `embedding.address` | `localhost:50051` (common) | `host:port` | run | где embedding-service; в compose — `embedding-service:50051` | ✅ |
| `embedding.text_source` | `lead` | `lead` / `body` | reindex | что векторизуем: `title + ". " + ` вводная часть (D35) или начало body | ✅ |
| `embedding.max_chars` | 1500 | 100–20 000 | reindex | обрезка текста по слову; модель читает 256 токенов (≈ 1000–1300 символов английского) и остальное отрезает сама | ✅ |
| `embedding.concurrency` | 4 | 1–32 | run | параллельных `Embed` на порцию; сервис по умолчанию считает в 1 поток | ✅ |
| `embedding.timeout_s` | 10 | (0; 120] | run | дедлайн одного `Embed` → код 1 | ✅ |
| `embedding.ready_timeout_s` | 120 | (0; 600] | run | сколько ждать готовности сервиса на старте (загрузка модели) | ✅ |
| `embedding.max_message_mb` | 4 | 1–64 | run | лимит gRPC-сообщения клиента | ✅ |
| `vectors.dims` | 384 | 1–4096 | reindex | `dims` в mapping; сверяется с ответом сервиса на старте | ✅ |
| `vectors.index_type` | `hnsw` | `hnsw` / `int8_hnsw` / `int4_hnsw` / `bbq_hnsw` / `flat` | reindex | явно: ES 9.6 по умолчанию ставит `bbq_hnsw` для dims ≥ 384 (D38) 🔬 | ✅ |
| `vectors.hnsw_m` / `hnsw_ef_construction` | 16 / 100 | 2–512 / 10–3200 | reindex | качество графа против скорости и памяти (для `*hnsw`) 🔬 | ✅ |
| `chunk.size_chars` / `overlap_chars` | — | | reindex | не делаем: контракт ДЗ — один вектор на статью (D46) | ❌ |

## Search API (`config/search-api.yaml`) — go 3, go 5

Env: `SEARCH_API__<SECTION>__<KEY>`. Все ключи go 3 применяются при **перезапуске** (кеша и живого обновления нет —
D-go3-7 A); для подбора без перезапуска — debug-переопределения в запросе (`debug.allow_param_overrides`).
Значения утверждены владельцем: запрос ДЗ (D-go3-4 A) + `minimum_should_match: 75%` по eval go 3 (D33); go 5 — kNN по
примеру ДЗ (D42), RRF 60 / 50 / 1:1 (D45).

| Ключ | По умолчанию | Диапазон | Когда | На что влияет | Статус |
|---|---|---|---|---|---|
| `server.host` / `port` | `0.0.0.0` / 8000 | порт 1–65535 | restart | адрес HTTP | ✅ |
| `server.graceful_shutdown_s` | 10 | 1–120 | restart | сколько ждать запросы в работе после SIGTERM | ✅ |
| `index.alias` | `wiki_pages` | `[a-z0-9][a-z0-9_-]*` | restart | что искать (ДЗ); тесты и eval — свой алиас | ✅ |
| `bm25.title_boost` / `body_boost` | 3 / 1 | (0; 20] | restart | `title^3`, `body^1` (ДЗ); eval: 1 / 2 / 5 — журнал | ✅ |
| `bm25.multi_match_type` | `best_fields` | `best_fields` / `most_fields` / `cross_fields` | restart | объединение полей (ДЗ = умолчание ES) 🔬 `cross_fields` | ✅ |
| `bm25.tie_breaker` | 0.0 | 0–1 | restart | вклад не лучшего поля при `best_fields` | ✅ |
| `bm25.operator` | `or` | `or` / `and` | restart | `and` — все слова обязательны | ✅ |
| `bm25.minimum_should_match` | `75%` | `""` / `N` / `N%` | restart | доля слов запроса, которые должны совпасть; `""` — выкл. (ДЗ) | ✅ |
| `bm25.fuzziness` | `""` (выкл.) | `""` / `AUTO` / `0`–`2` | restart | опечатки 🔬; в debug `fuzziness=` выключает | ✅ |
| `bm25.fuzziness_max_terms` | 2 | 1–32 | restart | fuzziness только для запросов до N слов (урок 4) | ✅ |
| `bm25.phrase_boost` | 0 (выкл.) | 0–20 | restart | `match_phrase` по title как `should` | ✅ |
| `paging.default_size` / `max_size` | 10 / 50 | 1–100 | restart | пагинация (ДЗ); вне — 422 | ✅ |
| `paging.max_window` | 10000 | 1–10000 | restart | `from + size` ≤ `max_result_window`, иначе 400 | ✅ |
| `query.max_len` / `max_terms` | 256 / 32 | 1–1024 / 1–128 | restart | валидация после нормализации (урок 4); вне — 422. Термы считаются как в анализаторе `standard`: `a-b` — 2, CJK — по иероглифу | ✅ |
| `search.timeout_ms` | 500 | 10–30000 | restart | `timeout` в теле `_search`; `timed_out` → 504 | ✅ |
| `search.request_timeout_ms` | 1000 | 50–60000, > `timeout_ms` | restart | HTTP-таймаут клиента на поиск → 504 (в него входит и ожидание свободного соединения пула) | ✅ |
| `search.connections_per_node` | 10 | 1–256 | restart | пул HTTP-соединений клиента к ES; всплеск сверх пула ждёт соединения и может уйти в 504; `/hybrid` держит два соединения на запрос. Не подбирали (D46) | ✅ |
| `debug.allow_param_overrides` | false | bool | restart | параметры в запросе — только отладка и eval: BM25 и `explain` (`/search`); `num_candidates`, `similarity` (`/semantic`); RRF, kNN и BM25 (`/hybrid`) | ✅ |
| `embedding.address` | `localhost:50051` (`common.yaml`) | `host:port` | restart | embedding-service для `/semantic`, `/hybrid`; compose — `embedding-service:50051` | ✅ |
| `embedding.timeout_ms` | 300 | 10–10000 | restart | дедлайн `Embed` для вектора запроса (урок 5: весь поиск ~200–300 мс); превышен — 504 | ✅ |
| `embedding.ready_timeout_ms` | 300 | 10–10000 | restart | сколько `/ready` ждёт готовности канала; не готов — `/ready` 503 (D44) | ✅ |
| `embedding.max_message_mb` | 4 | 1–64 | restart | лимит gRPC-сообщения клиента | ✅ |
| `knn.default_k` / `max_k` | 10 / 50 | 1–100, default ≤ max | restart | `k` без параметра (пример ДЗ) / верх `k`, вне — 422 | ✅ |
| `knn.num_candidates_factor` / `min_num_candidates` | 10 / 100 | 1–100 / 1–10000 | restart | `num_candidates = min(10000, max(min, k·factor))` — пример ДЗ k 10 → 100 (D42); качество ANN против скорости 🔬 | ✅ |
| `knn.similarity` | `null` (выкл.) | −1…1 | restart | порог сырого cosine (D-go5-7 A) | ✅ |
| `hybrid.rank_constant` | 60 | 1–1000 | restart | RRF `Σ w/(c + rank)` (урок 6, умолчание ES) 🔬 | ✅ |
| `hybrid.window` | 50 | 1–200, ≥ `knn.max_k` | restart | сколько кандидатов берёт каждая ветка | ✅ |
| `hybrid.bm25_weight` / `knn_weight` | 1.0 / 1.0 | 0–20, не оба 0 | restart | взвешенный RRF; 0 — ветка выключена 🔬 | ✅ |
| `hybrid.alpha*` (динамическая альфа, вводный урок) | — | | | не делали: выбран RRF (D45) | ❌ |
| `suggest.default_size` / `max_size` | 5 / 10 | 1–50, default ≤ max | restart | статей в подсказках `/suggest` (go 6, D48) | ✅ |
| `suggest.min_chars` | 2 | 1–64 | restart | `q` короче — пустой ответ без ES (поле спрашивает на каждый символ). Таймаут запроса — общий `search.timeout_ms` | ✅ |
| `suggest.correction_field` | `body` | `title` \| `body` | restart | откуда «возможно, вы имели в виду» берёт слова; в `body` словарь богаче. Берутся термы индекса: при `indexer.analyzer: english` это были бы основы слов («distribut»), сейчас `standard` | ✅ |
| `suggest.max_edits` | 2 | 1–2 | restart | сколько букв может поменять исправление (term suggester ES) | ✅ |

Производительность на большом корпусе (в go 5 не проверяли — D46): сортировка `[_score, id]` (стабильные страницы) отключает в ES
отсечение top-k (block-max WAND) — скорится каждое совпадение; на 100 документах незаметно, проверить нагрузкой.

Убраны из каталога prep: `cache.ttl_s` (кеша нет — D-go3-7 A), `highlight.*` (сниппеты в UI решили не показывать — D49).
## Embedding Service (`config/embedding-service.yaml`) — go 4

Env: `EMBEDDING_SERVICE__<SECTION>__<KEY>`. Смена `model.*` (кроме `expected_dims`, `device`, `torch_threads`) меняет векторы —
нужна переиндексация. Убраны из каталога prep: `server.max_batch` (метода-батча нет, D36), `grpc_max_workers`
(`grpc.aio` без пула потоков; inference — `inference_workers`).

| Ключ | По умолчанию | Диапазон | Когда | На что влияет | Статус |
|---|---|---|---|---|---|
| `model.name` | `sentence-transformers/all-MiniLM-L6-v2` | непустой | reindex | смена модели = новая размерность и переиндексация | ✅ |
| `model.revision` | `1110a243…` (40 hex) | коммит HF | reindex | закреплённая версия весов (воспроизводимость) | ✅ |
| `model.expected_dims` | 384 | 1–4096 | restart | проверка при старте: модель ↔ mapping | ✅ |
| `model.normalize` | true | bool | reindex | длина вектора 1 (cosine = dot, D37); у all-MiniLM-L6-v2 нормализация встроена — `false` ничего не меняет | ✅ |
| `model.max_seq_length` | 256 | 16–512 | reindex | сколько токенов читает модель, остальное отрезается | ✅ |
| `model.device` | `cpu` | `cpu` | restart | образ и lock — CPU-сборка torch | ✅ |
| `model.torch_threads` | 0 (как решит torch) | 0–64 | restart | потоков на один inference | ✅ |
| `server.host` / `port` | `0.0.0.0` / 50051 | порт 1–65535 | restart | адрес gRPC | ✅ |
| `server.inference_workers` | 1 | 1–8 | restart | параллельных inference (каждый ещё и многопоточен) | ✅ |
| `server.max_concurrent_rpcs` | 64 | 1–10 000 | restart | вызовов в сервере одновременно (health тоже); сверх — `RESOURCE_EXHAUSTED` сразу | ✅ |
| `server.max_text_chars` | 20 000 | 1–1 000 000 | restart | длиннее — `INVALID_ARGUMENT` | ✅ |
| `server.grpc_max_message_mb` | 4 | 1–64 | restart | больше — `RESOURCE_EXHAUSTED` | ✅ |
| `server.warmup_on_start` | true | bool | restart | пробный inference до открытия порта | ✅ |
| `server.graceful_shutdown_s` | 10 | 0–60 | restart | сколько ждать запросы в работе после SIGTERM | ✅ |

## Web (`config/web.yaml`) — go 6

Читается при сборке (`web/vite.config.ts`), проверяется схемой `web/config.schema.json`; env — `WEB__<SECTION>__<KEY>`
при `npm run build`. «Когда» у всех — rebuild (значения вшиваются в бандл). Адреса API нет: UI ходит в `/api`
(nginx в compose, прокси Vite в dev — D49).

| Параметр | По умолчанию | Диапазон | Когда | Что даёт | Статус |
|---|---|---|---|---|---|
| `search.default_mode` | `hybrid` | `bm25` \| `semantic` \| `hybrid` | rebuild | режим нового поиска; гибрид — лучший nDCG@10 в go 5 | ✅ |
| `search.page_size` | 10 | 1–50, ≤ `paging.max_size` | rebuild | результатов на странице во всех режимах | ✅ |
| `search.vector_top_k` | 50 | 1–50, ≤ `knn.max_k` | rebuild | `k` у `/semantic` и `/hybrid`; страницы режет браузер (D49) | ✅ |
| `search.max_query_len` | 256 | 1–1024 | rebuild | длина поля ввода (= `query.max_len` search-api) | ✅ |
| `search.max_window` | 10 000 | 50–100 000 | rebuild | последняя страница BM25: `from + size` ≤ этого (= `paging.max_window` search-api, дальше 400) | ✅ |
| `suggest.enabled` | true | bool | rebuild | подсказки под полем поиска | ✅ |
| `suggest.min_chars` | 2 | 1–64 | rebuild | с какой длины спрашивать `/suggest` | ✅ |
| `suggest.debounce_ms` | 150 | 0–2000 | rebuild | пауза после последнего символа | ✅ |
| `suggest.size` | 5 | 1–10, ≤ `suggest.max_size` | rebuild | статей в подсказках | ✅ |
| `thumbnails.enabled` / `size_px` | true / 96 | bool / 32–400 | rebuild | миниатюры статей из Википедии (показ 48 px) | ✅ |
| `thumbnails.api_url` | `https://en.wikipedia.org/w/api.php` | `https://<lang>.wikipedia.org/w/api.php` | rebuild | MediaWiki action API, один запрос на страницу выдачи; другой хост не пустит CSP nginx | ✅ |
| `http.timeout_ms` | 5000 | 500–9000 | rebuild | лимит одного запроса к API; nginx режет запрос на 10 с (`proxy_read_timeout`) | ✅ |
| `http.retry` | 1 | 0–3 | rebuild | повторы GET при сетевой ошибке и 503 | ✅ |
| `dev.api_target` | `http://127.0.0.1:8000` | http(s) | restart dev | куда `npm run dev` проксирует `/api` | ✅ |
| `SEARCH_DEBOUNCE_MS`, `API_BASE_URL` (prep) | — | | | поиск — по Enter/кнопке, адрес — `/api` (D49) | ❌ |

## Журнал подбора

Набор — [`eval/queries.yaml`](../eval/queries.yaml) (25 запросов, правила — [`eval/README.md`](../eval/README.md)), K = 10,
каждый запрос 5 раз (задержка — клиент, локальный стек, Windows; P99 по 125 запросам шумит единичными выбросами).
Индекс `wiki_pages_v2` (100 статей, `standard`, body «минимум ДЗ»); варианты индекса — отдельные алиасы
`wiki_pages_eval_*`, рабочий алиас не трогался. На 25 запросах 0.04 nDCG ≈ 2–3 запроса.

| Дата | Конфигурация (отличие от baseline) | nDCG@10 | MRR@10 | Recall@10 | P@10 | P50 / P99 мс | Итог |
|---|---|---|---|---|---|---|---|
| 2026-12-21 | **baseline** = запрос ДЗ | 0.799 | 0.893 | 0.795 | 0.372 | 11.5 / 69.1 | повтор — те же метрики ✅ |
| 2026-12-21 | `tie_breaker` 0.3 | 0.803 | 0.890 | 0.805 | 0.376 | 11.2 / 16.3 | ≈ baseline |
| 2026-12-21 | `type` `most_fields` | 0.811 | 0.890 | 0.805 | 0.376 | 11.3 / 96.4 | ≈ |
| 2026-12-21 | `type` `cross_fields` | 0.856 | 0.960 | 0.801 | 0.372 | 11.6 / 33.8 | лучший одиночный; другая модель полей (q07 хуже) |
| 2026-12-21 | `operator` `and` | 0.793 | 0.920 | 0.697 | 0.312 | 9.6 / 12.8 | полнота падает (q10 → 0) |
| 2026-12-21 | **`minimum_should_match` 75%** | **0.839** | **0.940** | 0.795 | 0.368 | 10.6 / 42.0 | **принято владельцем (D33)**: +q03, q06, q25; −q12, q18 |
| 2026-12-21 | `fuzziness` AUTO (≤ 2 слов) | 0.815 | 0.933 | 0.810 | 0.380 | 11.5 / 25.0 | опечатка q09 0 → 1, но шум на q02, q04, q14 |
| 2026-12-21 | `phrase_boost` 2 | 0.799 | 0.893 | 0.795 | 0.372 | 10.7 / 213.2 | без эффекта |
| 2026-12-21 | `title_boost` 1 / 2 / 5 | 0.850 / 0.812 / 0.798 | 0.940 / 0.893 / 0.893 | 0.801 / 0.799 / 0.795 | 0.372 / 0.372 / 0.372 | ≈ 10 / 14 | 1 лучше, но ДЗ требует `title^3` — не меняем |
| 2026-12-21 | каталог prep: tie 0.3 + msm 75% + fuzzy + phrase 2 | 0.855 | 0.980 | 0.811 | 0.376 | 12.3 / 39.3 | = msm 75% + fuzzy (0.855 / 0.980) |
| 2026-12-21 | `cross_fields` + msm 75% | 0.850 | 0.960 | 0.795 | 0.368 | 9.9 / 16.1 | |
| 2026-12-21 | индекс `english` (стемминг) | 0.782 | 0.920 | 0.779 | 0.364 | 9.4 / 12.3 | хуже: q02 0.75 → 0.57, q06 0.43 → 0.20, q11 1.00 → 0.85 |
| 2026-12-21 | индекс: строгая очистка body + `exclude_sections` | 0.797 | 0.893 | 0.808 | 0.372 | 8.9 / 16.6 | ≈ baseline: решения go 2 (D24, D25) подтверждены |
| 2026-12-21 | индекс `english` + строгая очистка | 0.785 | 0.920 | 0.798 | 0.364 | 9.1 / 13.5 | хуже |

### go 5 — BM25 против kNN и гибрида (набор v2)

Набор v2 (D-go5-8 A): пул дополнен топ-20 `/semantic`, `/hybrid` и `/hybrid` без `minimum_should_match`; заново
размечены только статьи, которых не показывала ни одна BM25-конфигурация (220, оценку 1 получили 5), спорные q02
(2 → 1: статьи о предмете в корпусе нет), q06 (+ Plankalkül, Konrad Zuse, ENIAC и его программистки), q24
(+ Software development) исправлены. Поэтому строки BM25 ниже **не сравнимы** с таблицей go 3 выше — baseline и
msm 75% пересчитаны на v2. Индекс `wiki_pages_v5` (схема 2, векторы title + вводная часть), embedding-service и
search-api локально, K = 10, 5 повторов, задержка — клиент (у `/semantic` и `/hybrid` в неё входит вектор запроса).

| Дата | Конфигурация | nDCG@10 | MRR@10 | Recall@10 | P@10 | P50 / P99 мс | Итог |
|---|---|---|---|---|---|---|---|
| 2026-12-21 | BM25 baseline = запрос ДЗ | 0.786 | 0.893 | 0.767 | 0.380 | 7.9 / 55.9 | повтор — те же метрики ✅ (6.7 / 11.0 мс) |
| 2026-12-21 | BM25 по умолчанию (msm 75%, D33) | 0.829 | 0.940 | 0.783 | 0.388 | 8.0 / 20.8 | D33 на v2 подтверждено |
| 2026-12-21 | **kNN `/semantic`** (k 10, `num_candidates` 100) | **0.867** | **0.980** | **0.879** | **0.436** | 23.0 / 38.0 | лучше BM25 по всем четырём; ДЗ ✅ |
| 2026-12-21 | kNN, `num_candidates` 15 (умолчание ES 1.5·k) | 0.867 | 0.980 | 0.879 | 0.436 | 23.3 / 30.3 | = 100: на 100 документах HNSW точен при любом NC |
| 2026-12-21 | **гибрид `/hybrid`** (RRF c 60, window 50, 1:1, msm 75%) | **0.882** | 0.980 | 0.870 | 0.432 | 38.5 / 65.4 | лучший nDCG при умолчаниях |
| 2026-12-21 | гибрид, BM25 без msm | 0.867 | 0.953 | 0.893 | 0.444 | 40.1 / 96.3 | полнота выше, верх хуже |
| 2026-12-21 | гибрид, веса BM25 2 : kNN 1 | 0.881 | 0.980 | 0.856 | 0.424 | 39.4 / 55.8 | ≈ |
| 2026-12-21 | гибрид, веса 1 : 2 | 0.881 | 0.980 | 0.873 | 0.436 | 38.9 / 55.4 | ≈ |
| 2026-12-21 | гибрид, `rank_constant` 10 | 0.889 | 0.980 | 0.888 | 0.444 | 37.6 / 56.6 | +0.007 nDCG (≈ шум, < 1 запроса) — кандидат, решает владелец |
| 2026-12-21 | гибрид, `window` 20 | 0.882 | 0.980 | 0.876 | 0.432 | 27.1 / 37.4 | = window 50 по качеству, быстрее на 11 мс; в конфиг — только вместе с `knn.max_k` ≤ 20 (см. ниже) |

По запросам (nDCG@10, msm 75% → kNN → гибрид): kNN выигрывает там, где слов запроса нет или они искажены —
q09 опечатка `elasticsearh` 0.00 → 0.84 → 0.84, q20 `inverted index` 0.51 → 0.64 → 0.68, q12, q13, q18; проигрывает
на точных терминах и именах — q14 `shard database` 0.92 → 0.80 → 0.88, q19 `fork of elasticsearch` 0.71 → 0.55 →
0.71, q02, q06. Гибрид забирает лучшее из обоих почти везде (урок 6: BM25 — точные термины, векторы — смысл), кроме
q12/q13/q18/q21, где msm 75% BM25-ветки тянет вниз. Все варианты — в бюджете урока 5 (200–300 мс, P99 ≤ 96 мс).
Умолчания не менялись (решения D42, D45); `rank_constant` 10 и `window` 20 — кандидаты для владельца.
Ограничение для `window` 20: search-api не стартует при `hybrid.window` < `knn.max_k` (сейчас 50, проверка в
`host/settings.py`), а веб просит у `/hybrid` `vector_top_k` 50 (`config/web.yaml`, ≤ `knn.max_k`). Значит, `window`
20 — это заодно `knn.max_k` 20 и `vector_top_k` ≤ 20, то есть в вебе не больше 20 результатов `/semantic` и `/hybrid`.
Прогон выше — debug-параметр `window=20` при k 10, конфиг он не проверял.

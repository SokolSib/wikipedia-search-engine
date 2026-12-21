# search-api

Поиск по индексу `wiki_pages`, долгоживущий HTTP-сервис (FastAPI + uvicorn):

- `GET /search` — полнотекстовый BM25 (ДЗ «BM25 Search API»): `multi_match` по `title^3`, `body^1`;
- `GET /semantic` — векторный kNN (ДЗ «Vector Search»): вектор запроса от embedding-service по gRPC → kNN по полю
  `embedding`;
- `GET /hybrid` — гибрид BM25 + kNN, слияние Reciprocal Rank Fusion в коде сервиса (D45).

## Запуск

```bash
uv run python -m wse_search_api                         # http://localhost:8000, OpenAPI — /docs
uv run python -m wse_settings show --service search-api # итоговая конфигурация и источник каждого значения
docker compose up -d search-api                         # в контейнере (ждёт healthy Elasticsearch)
```

Секреты search-api не нужны: секции `postgres` в его схеме нет, `PG_PASSWORD` можно не задавать. Нужны только
Elasticsearch (`elasticsearch.url`, по умолчанию `http://localhost:9200`) и для `/semantic`/`/hybrid` —
embedding-service; адреса переопределяются env, например
`export SEARCH_API__ELASTICSEARCH__URL=http://localhost:9200` (PowerShell: `$env:SEARCH_API__ELASTICSEARCH__URL = "..."`).

Индекс строит indexer (`uv run python -m wse_indexer`). Пока алиаса `wiki_pages` нет, сервис работает, но `/ready` = 503,
`/search` = 503 `index_unavailable`. `/semantic` и `/hybrid` нужен ещё embedding-service (`uv run python -m
wse_embedding_service`, адрес — `embedding.address` в `config/common.yaml`). Без него сервис стартует и `/search`
работает, а `/semantic`/`/hybrid` отвечают 503/504 и `/ready` = 503 (D44).

## API

| Метод | Параметры | Ответ |
|---|---|---|
| `GET /search` | `q` (обязателен; после нормализации 1..256 символов, ≤ 32 слов), `from` ≥ 0 (0), `size` 1..50 (10) | 200 `{"hits":[{"title","url","score"}],"total":17,"from":0,"size":10}` |
| `GET /semantic` | `q` (те же правила), `k` 1..50 (10) | 200 `{"hits":[{"title","url","score"}]}` — k ближайших по косинусу, score по убыванию (при равенстве — по url) |
| `GET /hybrid` | `q`, `k` 1..50 (10) | 200 `{"hits":[...]}` — RRF двух списков: BM25 (как `/search`) и kNN |
| `GET /suggest` | `q` (может быть пустым), `size` 1..10 (5) | 200 `{"articles":[{"title","url"}],"did_you_mean":"…"\|null}` — подсказки поля поиска веб-интерфейса (go 6) |
| `GET /health` | — | 200 `{"status":"ok"}` — процесс жив |
| `GET /ready` | — | 200 `{"status":"ready","checks":{...}}` / 503 `not_ready` с причиной: ES недоступен, нет алиаса, чужая версия схемы, `dims` поля `embedding` в индексе ≠ размеру векторов запроса (384), embedding-service не готов |

```text
GET /search?q=elasticsearch&from=0&size=3
{"hits":[{"title":"Elasticsearch","url":"https://en.wikipedia.org/wiki/Elasticsearch","score":16.33}, ...],
 "total":17,"from":0,"size":3}
```

- `score` — сырой BM25-скор Elasticsearch: сравним только внутри одного ответа, не нормирован в 0..1.
- Сортировка: `_score` по убыванию, при равенстве — `id` по возрастанию (страницы не «плавают»).
- Пагинация `from`/`size`: `from + size` ≤ 10000 (`index.max_result_window`), иначе 400.

```text
GET /semantic?q=how search engines work&k=10
{"hits":[{"title":"Search engine (computing)","url":"https://en.wikipedia.org/wiki/Search_engine_(computing)","score":0.8503},
 ... {"title":"Information retrieval",...,"score":0.77}, ... {"title":"Elasticsearch",...,"score":0.7317},
 {"title":"Apache Lucene",...,"score":0.7314}, ...]}
```

- `score` у `/semantic` — скор kNN Elasticsearch для `cosine`: `(1 + cos) / 2`, в 0..1. Пагинации нет: ответ — top k.
- `score` у `/hybrid` — RRF-скор `Σ weight / (rank_constant + rank)` по двум спискам (ранг с 1; документ, которого
  нет в списке, из него ничего не получает). Равные скоры — по лучшему рангу, затем по `url`. Абсолютное значение
  смысла не имеет, только порядок.

`/suggest` (D48) — один запрос к Elasticsearch без embedding-service:

- `articles` — `match_bool_prefix` по `title` с `operator: and`: все слова `q`, последнее — как префикс
  (`apache l` → Apache Lucene, Apache License), лучшие по BM25.
- `did_you_mean` — term suggester (`suggest_mode: missing`) по полю `suggest.correction_field` (`body`): слова `q`,
  которых нет в индексе, заменяются ближайшими (≤ `max_edits` букв), регистр слова пользователя сохраняется
  (`Elasticsearh` → `Elasticsearch`). Только когда статей не нашлось. Последнее слово без пробела после него ещё
  набирается: его исправление в более короткое не предлагается (`how elast` → `null`, `how elast ` → `how east`) —
  поле отправляет `q` с пробелом в конце, когда слово дописано. Ограничения ES по умолчанию: первая буква должна
  совпасть (`prefix_length` 1: `kucene` → `kleene`), слова короче 4 букв не исправляются (`min_word_length`), опечатка,
  которая сама встречается в текстах корпуса, не исправляется (`missing`). Нечего исправлять — `null`.
- `q` короче `suggest.min_chars` (2) после нормализации — пустой ответ без ES; поле спрашивает на каждый символ, это не
  ошибка. Длина и число слов — те же лимиты, что у `/search` (422).

### Ошибки

Единый формат `{"error":{"code","message","details"?}}`:

| HTTP | `code` | Когда |
|---|---|---|
| 422 | `validation_error` | нет `q`, пустой после нормализации, длиннее лимита, не число в `from`/`size`, `size` вне 1..50, debug-параметры при выключенном debug |
| 400 | `result_window_exceeded` | `from + size` > 10000 |
| 503 | `index_unavailable` / `search_unavailable` | нет алиаса `wiki_pages` / Elasticsearch недоступен |
| 504 | `search_timeout` | поиск не уложился в `search.timeout_ms` (частичную выдачу не отдаём) или клиент не дождался ES за `search.request_timeout_ms` — сюда же попадают таймаут соединения и ожидание свободного соединения пула (`search.connections_per_node`) |
| 502 | `search_backend_error` | Elasticsearch ответил ошибкой или упал на части шардов (частичную выдачу не отдаём) |
| 422 | `validation_error` | `k` вне 1..50; `num_candidates` < `k` (у `/hybrid` — < `window`) или > 10000; `window` < `k` у `/hybrid`; оба веса 0; неизвестный параметр запроса (`unknown parameters: …`) |
| 503 | `embedding_unavailable` | embedding-service недоступен или перегружен (`/semantic`, `/hybrid`) |
| 504 | `embedding_timeout` | вектор запроса не получен за `embedding.timeout_ms` |
| 502 | `embedding_error` | embedding-service отклонил запрос или вернул вектор не той размерности |

ES перегружен (429, 503 от кластера) — тоже 503 `search_unavailable`. Подробности ошибки ES (адреса узлов) пишутся в
лог, клиенту — короткое сообщение. `/health` и `/ready` отвечают и на `HEAD` (пробы балансировщика), 405 несёт `Allow`. `total` точен до 10 000 совпадений, дальше —
нижняя граница (умолчание ES `track_total_hits`).

Сроки `/semantic` и `/hybrid` складываются по шагам: вектор — до `embedding.timeout_ms` (300 мс), затем поиск — до
`search.request_timeout_ms` (1 с); общего дедлайна нет, худший случай ≈ 1.3 с (D47). `/hybrid` держит на запрос два
соединения пула ES (`search.connections_per_node`).

### Debug-режим (только для подбора и отладки)

`SEARCH_API__DEBUG__ALLOW_PARAM_OVERRIDES=true` разрешает переопределить в запросе параметры BM25 (`title_boost`,
`body_boost`, `type`, `tie_breaker`, `operator`, `minimum_should_match`, `fuzziness`, `fuzziness_max_terms`,
`phrase_boost`) и `explain=true` (объяснение скоринга в каждом hit). По умолчанию выключено: такие параметры → 422.
Пустые `minimum_should_match=` и `fuzziness=` выключают параметр — так получается запрос ДЗ без 75% (baseline eval).
Границы те же, что у конфигурации (`title_boost` ≤ 20, `fuzziness_max_terms` ≤ 32).

Там же `/semantic` принимает `num_candidates` (k..10000) и `similarity` (−1..1, порог сырого косинуса), а `/hybrid` —
ещё `rank_constant` (1..1000), `window` (1..200), `bm25_weight`/`knn_weight` (0..20; 0 выключает ветку — она не
выполняется, оба 0 — 422) и параметры
BM25-ветки, как у `/search`. Ими пользуется `eval` (`--param`).

## Запрос к Elasticsearch

Значения по умолчанию — запрос ДЗ (D-go3-4 A) плюс `minimum_should_match: 75%`, выбранный владельцем по eval (D33);
остальные ключи добавляются, только если отличаются от умолчаний ES:

```json
{"query":{"multi_match":{"query":"distributed systems","fields":["title^3","body^1"],"type":"best_fields","minimum_should_match":"75%"}},
 "from":0,"size":10,"timeout":"500ms","sort":[{"_score":{"order":"desc"}},{"id":{"order":"asc"}}],
 "track_scores":true,"_source":["title","url"]}
```

kNN (`/semantic`; `num_candidates = min(10000, max(100, k · 10))` — для k = 10 это 100, как в примере ДЗ):

```json
{"knn":{"field":"embedding","query_vector":[0.012, ...],"k":10,"num_candidates":100},
 "size":10,"_source":["title","url"],"timeout":"500ms"}
```

`/hybrid` делает оба запроса параллельно: BM25 — top `window` (50), kNN — `k = window`; затем RRF и top k. RRF
считается в search-api, потому что `retriever.rrf` Elasticsearch требует платной лицензии (на basic — 403, D45).

## Конфигурация

`config/common.yaml` (`elasticsearch`, `logging`) + `config/search-api.yaml`; env `SEARCH_API__<SECTION>__<KEY>`.
Все ключи — в [`docs/tuning.md`](../../docs/tuning.md), раздел Search API. Применяются при перезапуске (кеша и
живого обновления нет — D-go3-7 A).

## Слои

`api` (FastAPI-роутеры, DTO, единый обработчик ошибок) → `business` (`search`, `semantic`, `hybrid`, `suggest`, `health`:
валидация → нормализация → query builder / RRF) → `integration` (`EsSearchIndex` на `AsyncElasticsearch`, `GrpcEmbeddingClient` поверх
общего клиента `wse_contracts.embedding`) → `domain`; сборка — `host/container.py`, запуск — `host/cli.py`.
Правила слоёв проверяет `lint-imports`.

## Тесты

- `tests/unit` — нормализация, query builder BM25 и kNN, RRF, сервисы с фейками индекса и эмбеддера, HTTP-контракт
  через `TestClient`, настройки, перевод ошибок клиента ES и gRPC в доменные (таймаут, недоступность, перегрузка,
  упавшие шарды, чужая размерность).
- `tests/integration` — реальный Elasticsearch, временный индекс по схеме `wse_contracts.index_schema`: title весомее
  body (пример ДЗ), пагинация, explain, нет алиаса или чужая схема → 503, недоступный ES не даёт стартовать; kNN —
ближайший документ первым, `k`/`num_candidates`; гибрид сверяется с RRF, посчитанным по ответам `/search` и
`/semantic`; без embedding-service BM25 работает, `/ready` = 503, `/semantic`/`/hybrid` = 503/504 (фейковый gRPC-сервер).

## Коды выхода

`0` — остановлен Ctrl+C после штатного завершения; `1` — не стартовал (ES недоступен на прогреве, порт занят);
`2` — ошибка конфигурации. SIGTERM (`docker stop`) тоже завершает штатно, код процесса — `143` (uvicorn
повторно поднимает сигнал).

Качество выдачи — [`eval/`](../../eval/README.md).

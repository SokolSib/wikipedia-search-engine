# search-api

Полнотекстовый поиск BM25 по индексу `wiki_pages` (ДЗ «BM25 Search API»): `GET /search` → `multi_match` по
`title^3`, `body^1` → `{"hits":[{title,url,score}], "total", "from", "size"}`. Долгоживущий HTTP-сервис (FastAPI + uvicorn).

## Запуск

```powershell
. "$env:USERPROFILE\wse-infra\local-credentials.ps1"   # не обязателен: search-api не ходит в PostgreSQL
uv run python -m wse_search_api                         # http://localhost:8000, OpenAPI — /docs
uv run python -m wse_settings show --service search-api # итоговая конфигурация и источник каждого значения
docker compose up -d search-api                         # в контейнере (ждёт healthy Elasticsearch)
```

Индекс строит indexer (`uv run python -m wse_indexer`). Пока алиаса `wiki_pages` нет, сервис работает, но `/ready` = 503,
`/search` = 503 `index_unavailable`.

## API

| Метод | Параметры | Ответ |
|---|---|---|
| `GET /search` | `q` (обязателен; после нормализации 1..256 символов, ≤ 32 слов), `from` ≥ 0 (0), `size` 1..50 (10) | 200 `{"hits":[{"title","url","score"}],"total":17,"from":0,"size":10}` |
| `GET /health` | — | 200 `{"status":"ok"}` — процесс жив |
| `GET /ready` | — | 200 `{"status":"ready","checks":{...}}` / 503 `not_ready` с причиной: ES недоступен, нет алиаса, чужая версия схемы |

```text
GET /search?q=elasticsearch&from=0&size=3
{"hits":[{"title":"Elasticsearch","url":"https://en.wikipedia.org/wiki/Elasticsearch","score":16.33}, ...],
 "total":17,"from":0,"size":3}
```

- `score` — сырой BM25-скор Elasticsearch: сравним только внутри одного ответа, не нормирован в 0..1.
- Сортировка: `_score` по убыванию, при равенстве — `id` по возрастанию (страницы не «плавают»).
- Пагинация `from`/`size`: `from + size` ≤ 10000 (`index.max_result_window`), иначе 400.

### Ошибки

Единый формат `{"error":{"code","message","details"?}}`:

| HTTP | `code` | Когда |
|---|---|---|
| 422 | `validation_error` | нет `q`, пустой после нормализации, длиннее лимита, не число в `from`/`size`, `size` вне 1..50, debug-параметры при выключенном debug |
| 400 | `result_window_exceeded` | `from + size` > 10000 |
| 503 | `index_unavailable` / `search_unavailable` | нет алиаса `wiki_pages` / Elasticsearch недоступен |
| 504 | `search_timeout` | поиск не уложился в `search.timeout_ms` (частичную выдачу не отдаём) или клиент не дождался ES за `search.request_timeout_ms` — сюда же попадают таймаут соединения и ожидание свободного соединения пула (`search.connections_per_node`) |
| 502 | `search_backend_error` | Elasticsearch ответил ошибкой или упал на части шардов (частичную выдачу не отдаём) |

ES перегружен (429, 503 от кластера) — тоже 503 `search_unavailable`. Подробности ошибки ES (адреса узлов) пишутся в
лог, клиенту — короткое сообщение. `/health` и `/ready` отвечают и на `HEAD` (пробы балансировщика), 405 несёт `Allow`. `total` точен до 10 000 совпадений, дальше —
нижняя граница (умолчание ES `track_total_hits`).

### Debug-режим (только для подбора и отладки)

`SEARCH_API__DEBUG__ALLOW_PARAM_OVERRIDES=true` разрешает переопределить в запросе параметры BM25 (`title_boost`,
`body_boost`, `type`, `tie_breaker`, `operator`, `minimum_should_match`, `fuzziness`, `fuzziness_max_terms`,
`phrase_boost`) и `explain=true` (объяснение скоринга в каждом hit). По умолчанию выключено: такие параметры → 422.
Пустые `minimum_should_match=` и `fuzziness=` выключают параметр — так получается запрос ДЗ без 75% (baseline eval).
Границы те же, что у конфигурации (`title_boost` ≤ 20, `fuzziness_max_terms` ≤ 32).

## Запрос к Elasticsearch

Значения по умолчанию — запрос ДЗ (D-go3-4 A) плюс `minimum_should_match: 75%`, выбранный владельцем по eval (D33);
остальные ключи добавляются, только если отличаются от умолчаний ES:

```json
{"query":{"multi_match":{"query":"distributed systems","fields":["title^3","body^1"],"type":"best_fields","minimum_should_match":"75%"}},
 "from":0,"size":10,"timeout":"500ms","sort":[{"_score":{"order":"desc"}},{"id":{"order":"asc"}}],
 "track_scores":true,"_source":["title","url"]}
```

## Конфигурация

`config/common.yaml` (`elasticsearch`, `logging`) + `config/search-api.yaml`; env `SEARCH_API__<SECTION>__<KEY>`.
Все ключи — в [`docs/tuning.md`](../../docs/tuning.md), раздел Search API. Применяются при перезапуске (кеша и
живого обновления нет — D-go3-7 A).

## Слои

`api` (FastAPI-роутеры, DTO, единый обработчик ошибок) → `business` (валидация → нормализация → query builder) →
`integration` (`EsSearchIndex` на `AsyncElasticsearch`) → `domain`; сборка — `host/container.py`, запуск — `host/cli.py`.
Правила слоёв проверяет `lint-imports`.

## Тесты

- `tests/unit` — нормализация, query builder, сервис с фейком индекса, HTTP-контракт через `TestClient`, настройки,
  перевод ошибок клиента ES в доменные (таймаут, недоступность, перегрузка, упавшие шарды) на заглушке клиента.
- `tests/integration` — реальный Elasticsearch, временный индекс по схеме `wse_contracts.index_schema`: title весомее
  body (пример ДЗ), пагинация, explain, нет алиаса или чужая схема → 503, недоступный ES не даёт стартовать.

## Коды выхода

`0` — остановлен Ctrl+C после штатного завершения; `1` — не стартовал (ES недоступен на прогреве, порт занят);
`2` — ошибка конфигурации. SIGTERM (`docker stop`) тоже завершает штатно, код процесса — `143` (uvicorn
повторно поднимает сигнал).

Качество выдачи — [`eval/`](../../eval/README.md).

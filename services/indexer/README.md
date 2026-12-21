# indexer — HTML из PostgreSQL в индекс Elasticsearch (ДЗ «Indexer»)

Отдельное приложение (`wse_indexer`): читает сохранённые краулером страницы из `pages`, извлекает `title` и чистый
`body`, получает вектор текста статьи от [embedding-service](../embedding_service/README.md) по gRPC (ДЗ «Embedding
Service») и заливает документы в Elasticsearch через Bulk API. HTML остаётся только в PostgreSQL; в индексе — `id`,
`url`, `title`, `body`, `embedding`. Модели и библиотек inference у indexer нет.

## Запуск

```bash
uv sync --all-packages
export PG_PASSWORD=...                       # пароль роли wiki
uv run python -m wse_pages_migrations up     # таблица pages
uv run python -m wse_crawler                 # страницы (если их ещё нет)
uv run python -m wse_embedding_service      # в отдельном терминале: gRPC :50051 (embedding.address)
uv run python -m wse_indexer                 # индекс wiki_pages
uv run python -m wse_settings show --service indexer
```

В Docker: `docker compose up` запускает indexer после завершения `crawler` (индексируется то, что краулер сохранил,
а не полупустая таблица) и когда health-check `embedding-service` — SERVING. Упал crawler — indexer не стартует, даже если `pages` заполнена прошлым запуском.
Повтор — `docker compose run --rm --no-deps indexer` (без `--no-deps` compose заново запустит migrations и crawler).
Итог печатается JSON-отчётом: индекс этой сборки и прошлый, прочитано / проиндексировано, пропуски по причинам,
ошибки bulk, число bulk-запросов, удалённые старые версии, получено векторов (`embedded`, из них по началу body —
`embedded_from_body`), время на векторы и общее.

Коды выхода: `0` — новый индекс собран, алиас переключён (неудачная уборка старых версий — только предупреждение,
повторит следующий запуск); `1` — сбой (PostgreSQL, Elasticsearch или embedding-service недоступны, embedding-service
вернул ошибку или вектор не той размерности, идёт другой запуск, документы не залились, индексировать нечего, имя алиаса занято индексом, Elasticsearch отклонил переключение ответом 4xx): **алиас указывает
на прошлую версию**, новый индекс удалён. Исключение — запрос `_aliases` остался без ответа (таймаут, обрыв) или получил 5xx: исход
неизвестен, новый индекс остаётся, проверить `GET _alias/wiki_pages`; `2` — ошибка конфигурации; `130` — прерван
(Ctrl+C, `docker stop`): до переключения новый индекс удаляется, после — в логе сказано, что он уже обслуживает;
прерван во время запроса `_aliases` — в логе «outcome unknown», проверить `GET _alias/wiki_pages`.

## Конвейер

```
pages (status 2xx, порциями по id)  ──► h1#firstHeading → title
                                     └─► #mw-content-text − script − style → текст через пробел → одна строка → body
                                     └─► title + ". " + вводные абзацы ──► embedding-service Embed ──► embedding
      ──► _bulk (bulk.batch_docs документов) ──► wiki_pages_v<N> ──► проверка ──► алиас wiki_pages → v<N>
```

1. **Блокировка**: транзакционный advisory lock в PostgreSQL — второй одновременный запуск сразу выходит с ошибкой.
2. **Новая версия** `wiki_pages_v<N+1>` (N — наибольшая существующая) со схемой из `wse_contracts.index_schema`;
   на время заливки `refresh_interval = -1`.
3. **Чтение** `pages` порциями (`read.batch_size`, keyset по `id`) и **извлечение**:
   - `title` — весь текст `h1#firstHeading` (у курсивных заголовков нет `span.mw-page-title-main`); нет `h1` — берётся
     `pages.title`; расхождение `h1` и `pages.title` — предупреждение в лог (парсеры crawler и indexer разошлись);
   - `body` — текст `body.content_selector` (`#mw-content-text`: статья без меню, оглавления и подвала) без
     `body.exclude_selectors` (`script`, `style` — как в ДЗ; внутри статьи 974 `<style>` на 100 страниц). Текстовые узлы
     склеиваются пробелом (иначе ячейки таблиц и пункты списков слипаются), пробелы схлопываются, пробел перед
     `.,;:!?)]}`, закрывающими слово, и после `([{` убирается (`.NET` и `.java` в начале слова сохраняют пробел — иначе
     `standard` склеит `legacy.net` в один токен; цена — «H 2 O» у `H<sub>2</sub>O`);
   - нет контейнера / пустой body / нет title — документ не индексируется, причина в отчёте;
   - текст для вектора (D35) — `title + ". " + ` вводная часть: абзацы до первого раздела (Parsoid — прямые `<p>`
     первой `<section>`, классический HTML — `<p>` до первого `h2`) без сносок `[1]`, `style`, `script`; обрезка
     `embedding.max_chars` по слову. Вводной части нет — начало body (`embedded_from_body` в отчёте).
   - **Вектор**: `Embed` по каждому документу порции, до `embedding.concurrency` запросов одновременно, дедлайн
     `embedding.timeout_s`. Ошибка или вектор не той длины — запуск останавливается (код 1, ретраев нет), новый
     индекс удаляется. До создания индекса indexer ждёт готовности сервиса (`embedding.ready_timeout_s`) и сверяет
     размерность пробным запросом с `vectors.dims`.
4. **Bulk**: `helpers.async_streaming_bulk`, по `bulk.batch_docs` документов, `_id = pages.id`; ошибка документа
   возвращается с `_id` и причиной (не теряется); ретраи — только `429` (back-pressure Elasticsearch). Порог
   `bulk.max_failed_docs` превышен — заливка останавливается сразу, а не шлёт остальное в сломанный кластер.
5. **Проверка**: вернуть `refresh_interval`, `refresh`, дождаться статуса `index.wait_for_status` (`green`: 0 реплик
   на одном узле), `count` = проиндексировано, документов больше нуля (пустая `pages` не заменит рабочий индекс
   пустым), ошибок ≤ `bulk.max_failed_docs`, в `_meta` версия схемы (индекс, удалённый во время заливки, `_bulk`
   пересоздал бы с динамическим mapping). Не прошло — новый индекс удаляется. Затем транзакция фиксируется и
   блокировка снимается: обрыв PostgreSQL на commit тоже удаляет новый индекс.
6. **Переключение**: один запрос `_aliases` (remove старый с `must_exist` + remove со всех `wiki_pages_v*` без
   `must_exist` + add новый): если алиас за время сборки переместили, Elasticsearch отклоняет запрос целиком (4xx), а не
   оставляет алиас на двух индексах; два первых запуска подряд (блокировка снята до переключения) тоже не оставят его
   на двух версиях. Ответ 5xx — исход неизвестен, новый индекс остаётся. Поиск видит старый
   индекс или новый, но
   никогда пустой или недостроенный. Затем удаляются лишние версии: для отката хранится `index.keep_previous`
   версий, и первой — та, что обслуживала алиас до запуска (а не более новый остаток упавшего запуска).

Повторный запуск (ДЗ: «без ошибок») строит следующую версию с теми же документами — дублей нет, поиск не прерывается.
Откат — вернуть алиас на прошлую версию вручную (`POST _aliases`). Если по имени `wiki_pages` уже лежит **индекс**
(например, созданный руками `PUT wiki_pages` из ДЗ), indexer его не трогает и выходит с ошибкой.

## Контракт

Интерфейс ДЗ `Run(ctx) error` → `IndexerService.run() -> IndexReport` (реализация `WikiIndexerService`), ошибка — исключение `IndexerError`.

Индекс — [`wse_contracts.index_schema`](../../libs/contracts/src/wse_contracts/index_schema.py) (его же читает
search-api): поля ровно из ДЗ (`embedding` — `dense_vector`, `dims` 384, `index: true`, `similarity: cosine`,
`index_options: {type: hnsw, m: 16, ef_construction: 100}` — явно, иначе ES 9.6 ставит `bbq_hnsw`, D38), `dynamic: strict` (поле не из контракта, например `html`, не попадёт молча),
`number_of_shards 1`, `number_of_replicas 0`, своя similarity BM25 для `title` и `body`. Анализатор по умолчанию —
`standard` (как в ДЗ, решение владельца go 2); `index.analyzer: english` объявляет свой анализатор `wse_text`
(стемминг, стоп-слова) — кандидат для eval на go 3, применяется переиндексацией.

```json
{"id": 1, "url": "https://en.wikipedia.org/wiki/Elasticsearch", "title": "Elasticsearch",
 "body": "Search engine based on Apache Lucene Elasticsearch Original author Shay Banon ...",
 "embedding": [-0.0412, 0.0187, ...]}
```

Elasticsearch 9 не возвращает векторы в `_source` по умолчанию: посмотреть документ целиком —
`"_source": {"exclude_vectors": false}` в теле `_search`.

Body начинается с инфобокса (он внутри `#mw-content-text`) и включает список литературы, навигационные шаблоны и
сноски `[1]` — так решено на go 2 (минимум ДЗ). Более строгая очистка включается конфигом без правки кода
(`body.exclude_selectors`, `body.exclude_sections`, анализ — `Search\go-2\analysis.md` D-go2-4) и проверяется метриками
на go 3.

## Параметры

`config/indexer.yaml`, реестр — [`docs/tuning.md`](../../docs/tuning.md#indexer-configindexeryaml--go-2-go-4).
Env: `INDEXER__<SECTION>__<KEY>`, например `INDEXER__BULK__BATCH_DOCS=100`, `INDEXER__INDEX__ANALYZER=english`.

## Тесты

- `tests/unit/test_indexer_html_extractor.py` — пример ДЗ, `script`/`style`, одна строка, склейка ячеек, пунктуация,
  курсивный заголовок, хвостовые разделы, вложенные исключения;
- `tests/unit/test_indexer_service.py` — версии и алиас, батчи bulk и keyset, ошибки не переключают алиас, пропуски,
  блокировка, отмена (Ctrl+C), отклонённое и неизвестное переключение, обрыв commit, индекс без схемы (фейки
  протоколов из `tests/fakes.py` ведут себя как ES: `count` до refresh — 0, `remove` алиаса с `must_exist`);
- `tests/unit/test_indexer_embedding_text.py` — текст для вектора: вводная часть, сноски, запасной вариант body,
  обрезка;
- `tests/unit/test_indexer_embedding_client.py` — gRPC-клиент против сервера в процессе: ответ, коды ошибок,
  дедлайн, ожидание готовности;
- `tests/unit/test_indexer_settings_and_cli.py` — настройки, коды выхода 0/1/2/130 и JSON-отчёт;
- `tests/integration/test_indexer_postgres_elasticsearch.py` — реальные PG и ES: mapping, документ, повтор, занятое
  имя алиаса, блокировка, ошибки bulk по документу, отказ переключения при сдвинутом алиасе, версия схемы; mapping
  `embedding` и вектор в документе, сервис недоступен, размерность 768, `INTERNAL` во время заливки (алиас на месте) —
  с фейковым gRPC-сервером;
- `libs/contracts/tests/unit/test_contracts_index_schema.py` — схема индекса.

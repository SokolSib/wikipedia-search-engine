# eval — оценка качества поиска

Золотой набор запросов `queries.yaml` и скрипт `wse_eval`, который гоняет набор через HTTP API search-api (`/search`,
`/semantic` или `/hybrid` — `--endpoint`) и считает
**nDCG@10, MRR@10, Recall@10, Precision@10** (смотрим вместе, не по одной) и задержку **P50 / P99** на стороне клиента.
Результаты подбора параметров — журнал в [`docs/tuning.md`](../docs/tuning.md).

```bash
# терминал search-api: для --param и pool нужен debug-режим — переменная задаётся ДО запуска сервиса
export SEARCH_API__DEBUG__ALLOW_PARAM_OVERRIDES=true
uv run python -m wse_search_api

# терминал eval, из корня репозитория (по умолчанию --queries eval/queries.yaml)
uv run python -m wse_eval run --api http://127.0.0.1:8000 --label default --repeat 5 --per-query
# baseline = запрос ДЗ без minimum_should_match (пустое значение выключает его)
uv run python -m wse_eval run --label baseline --param minimum_should_match= --repeat 5 --per-query
uv run python -m wse_eval run --param tie_breaker=0.3 --param fuzziness=AUTO
# kNN и гибрид (нужен embedding-service); k = 10 берётся из --k, endpoint — только из --endpoint
uv run python -m wse_eval run --label semantic --endpoint semantic --repeat 5 --per-query
uv run python -m wse_eval run --label hybrid-c10 --endpoint hybrid --param rank_constant=10 --repeat 5
# кандидаты для разметки
uv run python -m wse_eval pool --depth 20 --param-set "minimum_should_match=" --param-set "fuzziness=AUTO"
# конфигурация пула может назвать свой endpoint
uv run python -m wse_eval pool --depth 20 --param-set "endpoint=semantic" --param-set "endpoint=hybrid"
```

PowerShell (Windows) — те же команды `wse_eval`, отличаются переменная окружения и две оговорки:

```powershell
$env:SEARCH_API__DEBUG__ALLOW_PARAM_OVERRIDES = "true"   # затем uv run python -m wse_search_api
# --api http://127.0.0.1:8000, а не localhost: на Windows первое соединение к localhost бывает ~2 с и портит P99
# пустой --param-set "" PowerShell 5.1 выбрасывает — конфигурацию пула задавать явно, как выше
```

`--repeat N` — каждый запрос N раз: выдача всех повторов обязана совпасть (колонка `stable`), задержка — по всем
запросам. Варианты индекса (анализатор, очистка body) сравниваются вторым экземпляром indexer и search-api на своём
алиасе — рабочий `wiki_pages` не трогается (порядок — в журнале подбора `docs/tuning.md`).

## Набор

- **25 запросов** по корпусу из 100 статей (обход от `Elasticsearch`, глубина 2): навигационные (название статьи),
  информационные (вопрос о предмете), многословные, с опечатками, примеры ДЗ (`distributed systems`, `elasticsearch`,
  `how search engines work`). Масштаб обоснован размером корпуса: у автора вводного урока 100–300 запросов на
  production-корпус; на 100 статей 25 запросов покрывают все тематические кластеры.
- Документ — **slug статьи** из URL (`Apache_Lucene`); оценки — только у статей корпуса.

## Правила разметки (записаны до разметки)

| Оценка | Когда |
|---|---|
| **2** | статья **о предмете запроса**: пользователь, задавший запрос, хотел бы открыть её первой (для навигационного запроса — сама статья; для вопроса — статья, которая на него отвечает) |
| **1** | статья **существенно про запрос**, но не о нём: близкий предмет, часть или обобщение (для `elasticsearch` — Kibana, Elastic (company), OpenSearch) |
| 0 / нет в списке | упоминает слова запроса, но про другое (навбоксы, списки, «см. также») |

- Оценивается **статья целиком по её предмету**, а не по тому, сколько раз в ней встречаются слова запроса.
- У каждого запроса **хотя бы одна** статья с оценкой ≥ 1; оценки 2 — обычно 1–3 статьи.
- Пул кандидатов — объединение топ-20 нескольких конфигураций (baseline, `fuzziness=AUTO`, `operator=and`, анализатор
  `english`, строгая очистка body), чтобы разметка не была подогнана под одну выдачу; статьи вне пула, но явно о
  предмете, добавляются по списку заголовков корпуса. Выбранная потом конфигурация `minimum_should_match: 75%` в пул
  не входила: в её топ-10 неразмеченные статьи вне пула есть только у q18 (AWS, FOSS, SaaS) и q25 (ENIAC programmers) —
  все по правилам 0, на метрики не влияют.
- Набор правится только вместе с журналом подбора: после правки baseline пересчитывается.
- У q02 `distributed systems` статьи о предмете в корпусе нет — это единственный запрос без оценки 2.

**Версия 2 (go 5, D-go5-8 A).** Пул дополнен топ-20 `/semantic`, `/hybrid` и `/hybrid` без `minimum_should_match` —
иначе kNN оценивался бы по разметке, подогнанной под BM25. По тем же правилам размечены только статьи, которых не
показывала ни одна BM25-конфигурация: 220 новых кандидатов, оценку 1 получили 5 (`OpenSearch_(software)` у q03 и
q13, `Search_engine_indexing` у q04, `Frances_Spence` и `Kathleen_Antonelli` у q06). Заодно закрыты спорные оценки,
найденные саморевью go 3 (эти статьи были в пуле BM25):
- q02: `Distributed_transaction` и `Shard_(database_architecture)` 2 → 1 (часть предмета, а не предмет);
- q06 `who wrote the first computer program`: + `Plankalkül`, `Konrad_Zuse`, `ENIAC`, `Jean_Bartik` — 1;
- q24 `how to become a programmer`: + `Software_development` — 1.

Поэтому метрики go 3 (набор v1) и go 5 (v2) не сравниваются напрямую — BM25 пересчитан на v2 (журнал подбора).

**Кто размечал.** По решению владельца (go 3, D-go3-9 C) разметку сделал Claude по этим правилам — это отступление
от правила курса «размечают люди, LLM-судья шумит». Следствие: метрики сравнивают конфигурации между собой на одном
наборе, но абсолютные значения не являются оценкой людей; спорные оценки отмечены комментарием в `queries.yaml`.

## Метрики

Для запроса с выдачей `ranked` (первые K) и оценками `judgments`:

- **Precision@K** = релевантных (оценка ≥ 1) в топ-K / K;
- **Recall@K** = релевантных в топ-K / всех релевантных запроса;
- **RR** = 1 / позиция первой релевантной в топ-K (0, если её нет); **MRR** — среднее по запросам;
- **nDCG@K** = DCG / идеальный DCG, `DCG = Σ (2^оценка − 1) / log2(позиция + 1)`.

Проверка из урока (unit-тест): нужны C2, C7; выдача C9, C2, C4, C7, C1 → Recall@5 = 1, Precision@5 = 0.4, MRR = 0.5.

# embedding-service — вектор текста по gRPC (ДЗ «Embedding Service»)

Отдельное приложение (`wse_embedding_service`): gRPC `embedding.EmbeddingService/Embed(text) -> vector` на модели
[`sentence-transformers/all-MiniLM-L6-v2`](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) —
вектор длины **384**. Indexer получает векторы только отсюда и не знает ни модели, ни библиотеки, ни где идёт
inference (ограничение курса 4); встроенный inference Elasticsearch (`semantic_text`, ELSER, inference pipeline) не
используется.

## Запуск

```bash
uv sync --all-packages
uv run python -m wse_embedding_service download        # модель (закреплённая ревизия) в кеш Hugging Face, ~90 МБ
uv run python -m wse_embedding_service                 # :50051, готов после загрузки и прогрева модели (~1–3 с)
uv run python -m wse_embedding_service health          # код 0, если SERVING
uv run python -m wse_embedding_service embed "How search engines work"   # dims=384 norm=1.0000 head=[...]
uv run python -m wse_settings show --service embedding-service
```

В Docker модель скачивается при сборке образа, в рантайме сервис работает без сети (`HF_HUB_OFFLINE=1`);
`docker compose up` запускает indexer только после того, как health-check сервиса — SERVING.

Коды выхода: `0` — остановлен SIGTERM / Ctrl+C после штатного завершения (SIGTERM во время загрузки модели не
теряется: обработчик ставится до загрузки, после неё сервис выходит, не открывая порт); `1` — не стартовал (модели нет, её
размерность ≠ `model.expected_dims`, порт занят) или сервер не ответил (`health`, `embed`), или не скачалась модель;
`2` — ошибка конфигурации.

## Контракт

[`proto/embedding.proto`](../../proto/embedding.proto) — ровно из ДЗ; сгенерированный код —
[`wse_contracts.embedding`](../../libs/contracts/src/wse_contracts/embedding) (`uv run poe proto`, CI сверяет
`poe proto-check`).

```proto
service EmbeddingService { rpc Embed(EmbedRequest) returns (EmbedResponse); }
message EmbedRequest  { string text = 1; }
message EmbedResponse { repeated float vector = 1; }
```

| Ответ | Когда |
|---|---|
| `OK`, 384 числа, длина вектора 1 | текст непустой и не длиннее `server.max_text_chars` |
| `INVALID_ARGUMENT` | пустой (или из пробелов) текст; длиннее `server.max_text_chars` (20 000 символов) |
| `RESOURCE_EXHAUSTED` | сообщение больше `server.grpc_max_message_mb` (4 МБ); в сервере уже `server.max_concurrent_rpcs` вызовов (64) — отказ сразу, а не бесконечная очередь |
| `INTERNAL` «inference failed» | сбой модели, вектор не той длины или с NaN (подробности — в логе) |
| `INTERNAL` «internal error» | непредвиденная ошибка (исключение — только в логе) |

Текст векторизуется как есть: что именно векторизовать, решает клиент (indexer — заголовок и вводная часть статьи,
D35). Модель читает первые `model.max_seq_length` = 256 токенов, остальное отрезает сама. Векторы нормализуются до
длины 1 (`model.normalize`, D37), в индексе `similarity: cosine` — как в ДЗ. У all-MiniLM-L6-v2 нормализация встроена
в саму модель (модуль `Normalize`), поэтому для неё `model.normalize: false` ничего не меняет.

Health — стандартный `grpc.health.v1.Health` для `""` и `embedding.EmbeddingService`: SERVING после прогрева,
NOT_SERVING с началом остановки — его видят открытые потоки `Watch`; новый `Check` сразу после этого получает
UNAVAILABLE (сервер уже не принимает вызовы). `health` и `embed` звонят на `127.0.0.1`, если сервис слушает все
адреса (`0.0.0.0`, `::`), иначе — на `server.host`. Сервер открывает порт только после загрузки модели и пробного inference, поэтому
первый запрос не «холодный».

## Слои

```
api/grpc (servicer, health) → business/embed (валидация, проверка вектора) → integration/model (SentenceTransformerModel)
host: settings, container (загрузка, проверка размерности, прогрев), server (grpc.aio, остановка), cli
```

Модель в Docker скачивается отдельным слоем сразу после сторонних зависимостей: правка кода не скачивает её заново,
правка `config/embedding-service.yaml` — скачивает.

Inference синхронный и нагружает CPU — он идёт в своём пуле потоков (`server.inference_workers`), event loop gRPC
продолжает отвечать на health. torch сам распараллеливает один inference по ядрам (`model.torch_threads`, 0 — по
умолчанию torch). torch — CPU-сборка (индекс `pytorch-cpu` в `pyproject.toml`): колёса с PyPI тянут CUDA.

## Параметры

`config/embedding-service.yaml`, реестр — [`docs/tuning.md`](../../docs/tuning.md#embedding-service-configembedding-serviceyaml--go-4).
Env: `EMBEDDING_SERVICE__<SECTION>__<KEY>`, например `EMBEDDING_SERVICE__SERVER__PORT=50052`.
Смена `model.*` (кроме `expected_dims`, `device`, `torch_threads`) меняет векторы — после неё нужна переиндексация.

## Тесты

- `tests/unit/test_embedding_service.py` — валидация текста, проверка размера и конечности вектора, ошибки модели;
- `tests/unit/test_embedding_grpc.py` — сервер в процессе с фейковой моделью: контракт ДЗ (и сгенерированный stub),
  коды ошибок, лимит сообщения, health и его NOT_SERVING при остановке, занятый порт;
- `tests/unit/test_embedding_settings_and_cli.py` — значения по умолчанию = ДЗ, неверная конфигурация, коды выхода;
- `tests/integration/test_embedding_model.py` — настоящая модель: 384, длина 1, повторяемость, «How search engines
  work» ближе к «Search Engine» и «Information Retrieval», чем к далёким текстам (пример ДЗ), несовпадение размерности
  останавливает старт.

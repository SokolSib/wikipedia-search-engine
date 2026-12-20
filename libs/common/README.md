# wse-common — общая обвязка сервисов

Аналог `md-common-*` / `md-infrastructure-core-*`.

| Модуль | Что |
|---|---|
| `wse_common.logging` | `configure_logging(settings.logging)`: JSON-строка на запись (`ts`, `level`, `logger`, `msg`, поля `extra`) или текст для локального чтения |
| `wse_common.db.DbExecutor` | async-пул psycopg: `fetch_all` / `fetch_one` / `execute`, `transaction()` (вложенные — savepoint), `statement_timeout` на сессию, лог медленных запросов (имя скрипта, без значений параметров) |
| `wse_common.db.UnitOfWork` | протокол для слоя business: `async with uow.transaction(): ...` — транзакции живут в business, не в DAO |
| `wse_common.db.SqlScriptReader` | SQL из `.sql`-файлов пакета через `importlib.resources` (аналог EmbeddedResource) |
| `wse_common.aio.run` | `asyncio.run` с `SelectorEventLoop` на Windows (psycopg не работает с Proactor) |

Параметры подключения — секция `postgres` в `config/common.yaml` (`docs/tuning.md`).

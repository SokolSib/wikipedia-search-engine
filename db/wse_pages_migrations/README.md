# wse-pages-migrations — миграции БД страниц

Отдельное приложение (как `*.DataAccess.Postgresql.Migrations` в md-office): запускается **до** сервисов, сервисы
от него не зависят и схему видят только через свои `.sql`.

## Запуск

```bash
uv run python -m wse_pages_migrations up       # применить новые
uv run python -m wse_pages_migrations status   # applied / pending / changed / missing
uv run python -m wse_pages_migrations verify   # код 1, если применённая миграция изменена или пропала из кода
```

Конфигурация — `config/common.yaml` (`postgres.*`, `logging.*`) + `config/migrations.yaml`; env `MIGRATIONS__<SECTION>__<KEY>`,
пароль — `PG_PASSWORD`. В docker-compose — one-shot сервис `migrations`, остальные ждут его успешного завершения.

## Как написать миграцию

```
src/wse_pages_migrations/versions/
  Mg20261221093000_CreateTable_Pages.py
  scripts/Mg20261221093000_CreateTable_Pages.sql
```

```python
from wse_pages_migrations.migration import Migration


class Mg20261221093000_CreateTable_Pages(Migration):
    description = "pages: crawled Wikipedia HTML (source of truth)"
```

- Имя `Mg<yyyyMMddHHmmss>_<Действие>_<Объект>`; версия — число из имени. Папка `versions/` плоская, без
  папок по годам: имя пакета Python не может начинаться с цифры (решение D13, `docs/decisions.md`).
- `up()` по умолчанию выполняет `scripts/<имя класса>.sql`; data-миграция может переопределить `up()`.
- SQL-файл начинается с комментария «что и почему»; объекты — `snake_case`.
- `down` нет: ошибка исправляется новой миграцией вперёд. **Применённую миграцию не правят** — `verify`/`up`
  сверяют checksum: sha256 скрипта, а если `up()` переопределён — скрипта и исходника класса (D15).
- **Версия новой миграции — новее всех применённых.** Миграция старее последней применённой (например, из
  поздно влитой ветки) не применяется: `status` показывает `out-of-order`, `up` и `verify` завершаются с кодом 1.
  Исправление — переименовать её на текущее время (D14).
- Схема и данные — разными миграциями; удаление колонки — в два этапа.

## Как устроен прогон

Одно выделенное соединение: `pg_try_advisory_lock` (ждёт до `migrations.lock_timeout_s`), таблица
`public.version_info(version, description, applied_at, checksum)`, каждая миграция — в своей транзакции вместе
с записью в `version_info`. Перед прогоном `discover()` проверяет соглашения (имена, вложенные пакеты, дубли версий,
`.sql` без класса) и падает, не трогая БД.

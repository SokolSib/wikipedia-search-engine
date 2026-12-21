# wse-settings — конфигурация сервисов

«Consul в репозитории» (модель md-consul): итоговое значение собирается из трёх слоёв, побеждает последний:

1. `config/common.yaml` — общее (берутся только секции, объявленные в схеме сервиса);
2. `config/<service>.yaml` — уровень сервиса;
3. переменные окружения `<SERVICE>__<SECTION>__<KEY>` (`SEARCH_API__BM25__TITLE_BOOST=5`). Значение, которое
   начинается с `[` или `{` и разбирается как JSON, становится списком или словарём
   (`CRAWLER__CRAWL__EXCLUDED_NAMESPACES='["Special","File"]'`); остальное — строка, скаляры приводит pydantic.

- **Схема** — pydantic-модель, наследник `SettingsModel` (`extra="forbid"`, неизменяемая). Неизвестный ключ, ошибка
  типа или диапазона → `ConfigError` с именем файла (или переменной) и ключа; сервис не стартует.
- **Секреты** в YAML не пишутся: `password: ${PG_PASSWORD}` подставляется из окружения (имя — `UPPER_SNAKE`,
  иначе ошибка); env-переопределение ключа побеждает плейсхолдер. Поля `SecretStr`, ключи
  `password/secret/token/api_key` и логин:пароль в URL маскируются в выводе и логе.
- Пустая секция (`postgres: {}`) — ошибка: иначе она молча стёрла бы унаследованную из `common.yaml`.
- **Каждый ключ — явно в файле**: тест `tests/test_config_consistency.py` проверяет, что у каждого поля схемы есть
  значение в YAML и каждый файл проходит схему.
- **Регистрация схемы** — entry point группы `wse.settings` в `pyproject.toml` приложения:
  `migrations = "wse_pages_migrations.settings:MigrationsSettings"`.

## Что видит приложение

```bash
uv run python -m wse_settings services
uv run python -m wse_settings show --service migrations
```

`show` знает сервисы с entry point; схема тестового стенда (`config/tests.yaml`) живёт в корневом `conftest.py`
и через CLI не показывается.

Печатает итоговые значения и источник каждого (`common.yaml` / `<service>.yaml` / `env:<VAR>`), секреты — `******`.
При старте сервис пишет тот же снимок в лог (`log_snapshot`).

Почему не pydantic-settings: он не сообщает, из какого источника пришло значение (решение D2, `docs/decisions.md`).

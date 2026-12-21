from __future__ import annotations

from psycopg.conninfo import make_conninfo as _make_conninfo
from wse_settings.sections import PostgresSettings


def make_conninfo(settings: PostgresSettings, *, application_name: str, database: str | None = None) -> str:
    """Строка подключения libpq; ``statement_timeout`` задаётся для каждой сессии через ``options``."""
    return _make_conninfo(
        host=settings.host,
        port=settings.port,
        dbname=database or settings.database,
        user=settings.user,
        password=settings.password.get_secret_value(),
        connect_timeout=settings.connect_timeout_s,
        application_name=application_name,
        options=f"-c statement_timeout={settings.statement_timeout_ms}",
    )

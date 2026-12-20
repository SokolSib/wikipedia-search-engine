from __future__ import annotations

from psycopg.conninfo import conninfo_to_dict
from pydantic import SecretStr
from wse_common.db import make_conninfo
from wse_settings.sections import PostgresSettings

SETTINGS = PostgresSettings(
    host="db",
    port=5433,
    database="wiki",
    user="wiki",
    password=SecretStr("pw"),
    pool_min_size=1,
    pool_max_size=5,
    connect_timeout_s=4,
    statement_timeout_ms=1500,
    slow_query_ms=500,
)


def test_conninfo_carries_connection_settings_and_statement_timeout() -> None:
    params = conninfo_to_dict(make_conninfo(SETTINGS, application_name="wse-test"))

    assert params["host"] == "db"
    assert params["port"] == "5433"
    assert params["dbname"] == "wiki"
    assert params["password"] == "pw"
    assert params["connect_timeout"] == "4"
    assert params["application_name"] == "wse-test"
    assert params["options"] == "-c statement_timeout=1500"


def test_database_can_be_overridden() -> None:
    assert conninfo_to_dict(make_conninfo(SETTINGS, application_name="x", database="other"))["dbname"] == "other"

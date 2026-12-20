from __future__ import annotations

import io
import json
import logging
import sys
from collections.abc import Iterator

import pytest
from wse_common.logging import JsonFormatter, configure_logging
from wse_settings.sections import LogFormat, LoggingSettings, LogLevel


@pytest.fixture(autouse=True)
def restore_root_logger() -> Iterator[None]:
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield
    root.handlers[:] = handlers
    root.setLevel(level)


def make_record(**extra: object) -> logging.LogRecord:
    record = logging.LogRecord("wse.test", logging.WARNING, __file__, 1, "hello %s", ("world",), None)
    record.__dict__.update(extra)
    return record


def test_json_formatter_writes_one_object_with_extra_fields() -> None:
    payload = json.loads(JsonFormatter().format(make_record(query="get_page.sql", elapsed_ms=12.5)))

    assert payload["level"] == "WARNING"
    assert payload["logger"] == "wse.test"
    assert payload["msg"] == "hello world"
    assert payload["query"] == "get_page.sql"
    assert payload["elapsed_ms"] == 12.5
    assert payload["ts"].endswith("+00:00")


def test_json_formatter_includes_exception() -> None:
    try:
        raise ValueError("boom")
    except ValueError:
        record = logging.LogRecord("wse.test", logging.ERROR, __file__, 1, "failed", None, sys.exc_info())

    payload = json.loads(JsonFormatter().format(record))
    assert "ValueError: boom" in payload["exc"]


def test_json_formatter_keeps_non_ascii_and_serialises_unknown_types() -> None:
    payload = json.loads(JsonFormatter().format(make_record(title="Поиск", obj=object())))
    assert payload["title"] == "Поиск"
    assert payload["obj"].startswith("<object object")


@pytest.mark.parametrize(("fmt", "is_json"), [(LogFormat.JSON, True), (LogFormat.TEXT, False)])
def test_configure_logging_sets_level_and_format(fmt: LogFormat, is_json: bool) -> None:
    stream = io.StringIO()
    configure_logging(LoggingSettings(level=LogLevel.INFO, format=fmt), stream=stream)

    logging.getLogger("wse.test").debug("hidden")
    logging.getLogger("wse.test").info("shown")

    lines = stream.getvalue().splitlines()
    assert len(lines) == 1
    assert ("{" in lines[0]) is is_json
    assert "shown" in lines[0]


def test_extra_fields_never_overwrite_core_fields() -> None:
    payload = json.loads(JsonFormatter().format(make_record(level="spoofed", msg_id=1)))
    assert payload["level"] == "WARNING"
    assert payload["extra_level"] == "spoofed"

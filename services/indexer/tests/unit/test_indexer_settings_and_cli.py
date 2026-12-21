"""Умолчания соответствуют заданию и решениям владельца go 2; неверное значение останавливает сервис с именем ключа."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import psycopg
import pytest
from wse_contracts.index_schema import ALIAS, Analyzer
from wse_indexer.domain.errors import IndexBuildError
from wse_indexer.domain.report import IndexReport
from wse_indexer.host import cli
from wse_indexer.host.container import indexer_options
from wse_indexer.host.settings import SERVICE_NAME, IndexerSettings, config_warnings
from wse_settings import ConfigError, load_settings

CONFIG_DIR = Path(__file__).parents[4] / "config"
ENV = {"PG_PASSWORD": "placeholder"}


def load(**env: str) -> IndexerSettings:
    return load_settings(SERVICE_NAME, IndexerSettings, config_dir=CONFIG_DIR, environ={**ENV, **env}).settings


def test_defaults_are_the_assignment_and_the_owner_decisions() -> None:
    settings = load()

    assert settings.index.alias == ALIAS == "wiki_pages"
    assert settings.index.analyzer is Analyzer.STANDARD  # D-go2-2 A
    assert settings.body.content_selector == "#mw-content-text"
    assert settings.body.exclude_selectors == ["script", "style"]  # D-go2-4 A
    assert settings.body.exclude_sections == [] and settings.index.synonyms == []
    assert (settings.index.shards, settings.index.replicas) == (1, 0)
    assert (settings.bulk.batch_docs, settings.read.batch_size, settings.bulk.max_failed_docs) == (50, 100, 0)


def test_settings_reach_the_service_options() -> None:
    options = indexer_options(load(INDEXER__BULK__BATCH_DOCS="7", INDEXER__INDEX__ANALYZER="english"))

    assert options.bulk_batch_docs == 7
    assert options.index.analyzer is Analyzer.ENGLISH
    assert options.extraction.exclude_selectors == ("script", "style")


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        ("INDEXER__INDEX__ALIAS", "Wiki_Pages", "index.alias"),
        ("INDEXER__INDEX__ANALYZER", "russian", "index.analyzer"),
        ("INDEXER__INDEX__WAIT_FOR_STATUS", "red", "index.wait_for_status"),
        ("INDEXER__BULK__BATCH_DOCS", "0", "bulk.batch_docs"),
        ("INDEXER__EMBEDDING__READY_TIMEOUT_S", "0", "embedding.ready_timeout_s"),
        ("INDEXER__EMBEDDING__ADDRESS", "no-port", "embedding.address"),
        ("INDEXER__VECTORS__INDEX_TYPE", "semantic_text", "vectors.index_type"),
        ("INDEXER__BULK__REFRESH_INTERVAL_DURING_LOAD", "fast", "bulk.refresh_interval_during_load"),
        ("INDEXER__READ__BATCH_SIZE", "0", "read.batch_size"),
    ],
)
def test_invalid_value_names_the_key(key: str, value: str, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        load(**{key: value})


def test_cli_exits_2_on_configuration_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("WSE_CONFIG_DIR", str(CONFIG_DIR))
    monkeypatch.setenv("PG_PASSWORD", "placeholder")
    monkeypatch.setenv("INDEXER__BULK__BATCH_DOCS", "0")

    assert cli.main([]) == 2
    assert "bulk.batch_docs" in capsys.readouterr().err


def run_cli(
    monkeypatch: pytest.MonkeyPatch, outcome: BaseException | None, *, switched: bool = False, sent: bool = False
) -> int:
    """``cli.main`` с подменённым прогоном: он заполняет отчёт, как это делает сервис, и завершается ``outcome``."""
    monkeypatch.setenv("WSE_CONFIG_DIR", str(CONFIG_DIR))
    monkeypatch.setenv("PG_PASSWORD", "placeholder")

    async def fake_index(settings: IndexerSettings, report: IndexReport) -> None:
        report.index, report.indexed, report.switched = "wiki_pages_v1", 3, switched
        report.switch_sent = sent or switched
        if outcome is not None:
            raise outcome

    monkeypatch.setattr(cli, "index", fake_index)
    return cli.main([])


def test_cli_success_exits_0_and_prints_the_json_report(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_cli(monkeypatch, None, switched=True) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["index"] == "wiki_pages_v1" and report["indexed"] == 3 and report["switched"] is True


@pytest.mark.parametrize(
    ("outcome", "code"),
    [
        (IndexBuildError("1 documents failed"), 1),
        (psycopg.OperationalError("connection refused"), 1),
        (KeyboardInterrupt(), cli.EXIT_INTERRUPTED),
        (asyncio.CancelledError(), cli.EXIT_INTERRUPTED),
    ],
)
def test_cli_failures_exit_with_their_code_and_print_no_report(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], outcome: BaseException, code: int
) -> None:
    assert run_cli(monkeypatch, outcome) == code
    assert capsys.readouterr().out == ""


def test_cli_interrupt_after_the_switch_says_the_new_index_serves(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_cli(monkeypatch, KeyboardInterrupt(), switched=True) == cli.EXIT_INTERRUPTED
    assert "after the alias switch: wiki_pages_v1 serves" in capsys.readouterr().err  # JSON-лог в stderr


def test_cli_interrupt_during_the_switch_says_the_outcome_is_unknown(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_cli(monkeypatch, asyncio.CancelledError(), sent=True) == cli.EXIT_INTERRUPTED
    err = capsys.readouterr().err
    assert "outcome unknown, check GET _alias/wiki_pages" in err and "still points at the previous" not in err


def test_cli_interrupt_before_the_switch_says_the_alias_is_untouched(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_cli(monkeypatch, KeyboardInterrupt()) == cli.EXIT_INTERRUPTED
    assert "the alias still points at the previous index" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("env", "warned"),
    [
        ({"INDEXER__INDEX__REPLICAS": "1"}, True),  # green ждёт реплику, которую единственный узел никогда не назначит
        ({"INDEXER__INDEX__REPLICAS": "1", "INDEXER__INDEX__WAIT_FOR_STATUS": "yellow"}, False),
        ({}, False),  # конфиг репозитория: 0 реплик, green
    ],
)
def test_replicas_with_green_are_a_startup_warning_not_an_error(env: dict[str, str], warned: bool) -> None:
    warnings = config_warnings(load(**env))

    assert bool(warnings) is warned
    assert all("index.replicas" in w and "single-node" in w for w in warnings)

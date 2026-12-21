"""Defaults match the assignment and the owner decisions of go 2; a wrong value stops the service with the key named."""

from __future__ import annotations

from pathlib import Path

import pytest
from wse_contracts.index_schema import ALIAS, Analyzer
from wse_indexer.host import cli
from wse_indexer.host.container import indexer_options
from wse_indexer.host.settings import SERVICE_NAME, IndexerSettings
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

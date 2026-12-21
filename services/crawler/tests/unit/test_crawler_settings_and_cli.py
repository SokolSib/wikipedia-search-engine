"""Defaults match the assignment (RULES §7.2); a wrong value stops the service with the key named."""

from __future__ import annotations

from pathlib import Path

import pytest
from wse_crawler.host import cli
from wse_crawler.host.settings import SERVICE_NAME, CrawlerSettings
from wse_settings import ConfigError, load_settings

CONFIG_DIR = Path(__file__).parents[4] / "config"
ENV = {"PG_PASSWORD": "placeholder"}


def load(**env: str) -> CrawlerSettings:
    return load_settings(SERVICE_NAME, CrawlerSettings, config_dir=CONFIG_DIR, environ={**ENV, **env}).settings


def test_defaults_are_the_assignment() -> None:
    crawl = load().crawl

    assert crawl.seed_url == "https://en.wikipedia.org/wiki/Elasticsearch"
    assert (crawl.max_depth, crawl.max_pages) == (2, 100)
    assert crawl.allowed_host == "en.wikipedia.org"


def test_politeness_defaults() -> None:
    http = load().http

    assert http.respect_robots
    assert http.rate_limit_rps <= 2
    assert "github.com/SokolSib/wikipedia-search-engine" in http.user_agent


def test_env_overrides_a_limit() -> None:
    assert load(CRAWLER__CRAWL__MAX_PAGES="20").crawl.max_pages == 20


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        ("CRAWLER__CRAWL__MAX_PAGES", "0", "crawl.max_pages"),
        ("CRAWLER__CRAWL__MAX_DEPTH", "-1", "crawl.max_depth"),
        ("CRAWLER__HTTP__RATE_LIMIT_RPS", "100", "http.rate_limit_rps"),
        ("CRAWLER__CRAWL__SEED_URL", "https://de.wikipedia.org/wiki/Elasticsearch", "allowed_host"),
    ],
)
def test_invalid_value_names_the_key(key: str, value: str, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        load(**{key: value})


def test_backoff_base_must_not_exceed_its_cap() -> None:
    with pytest.raises(ConfigError, match="max_backoff_s"):
        load(CRAWLER__HTTP__BACKOFF_BASE_S="5", CRAWLER__HTTP__MAX_BACKOFF_S="2")


def test_cli_exits_2_on_configuration_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("WSE_CONFIG_DIR", str(CONFIG_DIR))
    monkeypatch.setenv("PG_PASSWORD", "placeholder")
    monkeypatch.setenv("CRAWLER__CRAWL__MAX_PAGES", "0")

    assert cli.main([]) == 2
    assert "crawl.max_pages" in capsys.readouterr().err

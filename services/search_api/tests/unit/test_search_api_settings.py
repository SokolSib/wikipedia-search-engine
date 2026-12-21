"""Settings: defaults equal the assignment, wrong values stop the start with the key in the message."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest
from wse_search_api.domain.query import Bm25Params
from wse_search_api.host.container import bm25_defaults, search_limits
from wse_search_api.host.settings import SERVICE_NAME, SearchApiSettings
from wse_settings import ConfigError, load_settings

CONFIG_DIR = Path(__file__).parents[4] / "config"


def load(**env: str) -> SearchApiSettings:
    environ = {f"SEARCH_API__{key}": value for key, value in env.items()}
    return load_settings(SERVICE_NAME, SearchApiSettings, config_dir=CONFIG_DIR, environ=environ).settings


def test_defaults_are_the_assignment_query_plus_the_owner_choice() -> None:
    settings = load()
    # title^3, body^1, best_fields, or (the assignment) + minimum_should_match 75% (owner, go 3 eval, D31)
    assert bm25_defaults(settings) == dataclasses.replace(Bm25Params(), minimum_should_match="75%")
    assert settings.index.alias == "wiki_pages"
    assert settings.debug.allow_param_overrides is False
    limits = search_limits(settings)
    assert (limits.default_size, limits.max_size, limits.max_window, limits.max_query_chars) == (10, 50, 10_000, 256)


def test_env_overrides_a_key() -> None:
    assert load(BM25__TITLE_BOOST="5").bm25.title_boost == 5


@pytest.mark.parametrize(
    ("key", "value", "fragment"),
    [
        ("BM25__TITLE_BOOST", "0", "title_boost"),
        ("BM25__FUZZINESS", "lots", "fuzziness"),
        ("BM25__MULTI_MATCH_TYPE", "phrase", "multi_match_type"),
        ("PAGING__DEFAULT_SIZE", "60", "default_size"),
        ("SEARCH__REQUEST_TIMEOUT_MS", "400", "request_timeout_ms"),
        ("INDEX__ALIAS", "Wiki", "alias"),
    ],
)
def test_bad_values_stop_the_start(key: str, value: str, fragment: str) -> None:
    with pytest.raises(ConfigError, match=fragment):
        load(**{key: value})

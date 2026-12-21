"""Settings: defaults equal the assignment, wrong values stop the start with the key in the message."""

from __future__ import annotations

import dataclasses
import re
from pathlib import Path

import pytest
from wse_search_api.domain.query import Bm25Params, HybridParams, KnnParams
from wse_search_api.host.container import bm25_defaults, hybrid_defaults, knn_defaults, ranked_limits, search_limits
from wse_search_api.host.settings import SERVICE_NAME, SearchApiSettings
from wse_settings import ConfigError, load_settings

CONFIG_DIR = Path(__file__).parents[4] / "config"


def load(**env: str) -> SearchApiSettings:
    environ = {f"SEARCH_API__{key}": value for key, value in env.items()}
    return load_settings(SERVICE_NAME, SearchApiSettings, config_dir=CONFIG_DIR, environ=environ).settings


def test_defaults_are_the_assignment_query_plus_the_owner_choice() -> None:
    settings = load()
    # title^3, body^1, best_fields, or (the assignment) + minimum_should_match 75% (owner, go 3 eval, D33)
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


def test_knn_and_hybrid_defaults_are_the_assignment_and_the_owner_choice() -> None:
    settings = load()
    assert knn_defaults(settings) == KnnParams()  # k 10 -> num_candidates 100 (assignment), no threshold (D-go5-7 A)
    assert KnnParams().candidates_for(settings.knn.default_k) == 100
    assert hybrid_defaults(settings) == HybridParams()  # RRF 60, window 50, weights 1/1 (D-go5-6 B)
    limits = ranked_limits(settings)
    assert (limits.default_k, limits.max_k, limits.max_query_chars) == (10, 50, 256)
    assert settings.embedding.address == "localhost:50051"  # config/common.yaml
    assert settings.embedding.timeout_ms == 300


@pytest.mark.parametrize(
    ("env", "fragment"),
    [
        ({"KNN__DEFAULT_K": "60"}, "default_k (60) must not exceed max_k (50)"),
        ({"KNN__SIMILARITY": "2"}, "similarity"),
        ({"KNN__MIN_NUM_CANDIDATES": "10001"}, "min_num_candidates"),
        ({"HYBRID__WINDOW": "40"}, "hybrid.window (40) must not be below knn.max_k (50)"),
        ({"HYBRID__BM25_WEIGHT": "0", "HYBRID__KNN_WEIGHT": "0"}, "must not both be 0"),
        ({"EMBEDDING__ADDRESS": "nohost"}, "address"),
        ({"EMBEDDING__TIMEOUT_MS": "0"}, "timeout_ms"),
    ],
)
def test_bad_knn_values_stop_the_start(env: dict[str, str], fragment: str) -> None:
    with pytest.raises(ConfigError, match=re.escape(fragment)):
        load(**env)

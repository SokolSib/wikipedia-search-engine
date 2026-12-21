"""Правило «каждый ключ виден в config/» (RULES §7.1): схемы и YAML-файлы согласованы для каждого сервиса."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from wse_settings import SettingsModel, load_settings, merge_files, missing_keys
from wse_settings.loader import COMMON_FILE, read_yaml
from wse_settings.registry import discover_schemas

ROOT = Path(__file__).parents[1]
CONFIG_DIR = ROOT / "config"
PLACEHOLDER = re.compile(r"\$\{([A-Z_][A-Z0-9_]*)\}")


@pytest.fixture(scope="module")
def schemas(harness_schema: type[SettingsModel]) -> dict[str, type[SettingsModel]]:
    return {**discover_schemas(), "tests": harness_schema}


def placeholder_env() -> dict[str, str]:
    """Фиктивное значение для каждого ``${VAR}`` из config/ — файлы валидируются без настоящих секретов."""
    names = {name for path in CONFIG_DIR.glob("*.yaml") for name in PLACEHOLDER.findall(path.read_text("utf-8"))}
    return dict.fromkeys(names, "placeholder")


def test_go0_services_are_registered(schemas: dict[str, type[SettingsModel]]) -> None:
    assert {"migrations", "tests"} <= schemas.keys()


def test_every_schema_field_is_written_in_yaml(schemas: dict[str, type[SettingsModel]]) -> None:
    missing = {
        service: keys
        for service, schema in schemas.items()
        if (keys := missing_keys(schema, merge_files(service, schema, CONFIG_DIR)[0]))
    }
    assert missing == {}


def test_every_service_configuration_passes_its_schema(schemas: dict[str, type[SettingsModel]]) -> None:
    for service, schema in schemas.items():
        load_settings(service, schema, config_dir=CONFIG_DIR, environ=placeholder_env())


# Читаются не-Python инструментами: их проверяет собственная схема (web: web/config.schema.json, Vitest и сборка).
NON_PYTHON = {"web": ROOT / "web" / "config.schema.json"}


def test_every_yaml_file_belongs_to_a_registered_service(schemas: dict[str, type[SettingsModel]]) -> None:
    files = {path.stem for path in CONFIG_DIR.glob("*.yaml")} - {Path(COMMON_FILE).stem}
    assert files - schemas.keys() - NON_PYTHON.keys() == set()


def test_non_python_configs_have_their_schema() -> None:
    for name, schema in NON_PYTHON.items():
        assert (CONFIG_DIR / f"{name}.yaml").is_file(), name
        assert schema.is_file(), schema


def test_every_common_section_is_used_by_some_service(schemas: dict[str, type[SettingsModel]]) -> None:
    declared = {section for schema in schemas.values() for section in schema.model_fields}
    assert set(read_yaml(CONFIG_DIR / COMMON_FILE)) - declared == set()


def test_web_stays_within_the_limits_of_search_api() -> None:
    """UI запрашивает то, что допускает search-api: за этими пределами любой семантический поиск или подсказка
    дали бы 422."""
    web = read_yaml(CONFIG_DIR / "web.yaml")
    api = read_yaml(CONFIG_DIR / "search-api.yaml")

    assert web["search"]["page_size"] <= api["paging"]["max_size"]
    assert web["search"]["vector_top_k"] <= api["knn"]["max_k"]
    assert web["search"]["vector_top_k"] <= api["hybrid"]["window"]
    assert web["search"]["max_query_len"] == api["query"]["max_len"]
    assert web["search"]["max_window"] == api["paging"]["max_window"]
    assert web["suggest"]["size"] <= api["suggest"]["max_size"]
    assert web["suggest"]["min_chars"] >= api["suggest"]["min_chars"]

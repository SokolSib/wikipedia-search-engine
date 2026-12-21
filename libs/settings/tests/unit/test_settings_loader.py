from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import Field
from wse_settings import ConfigError, SettingsModel, SourceKind, find_config_dir, load_settings, missing_keys
from wse_settings import cli as settings_cli
from wse_settings.loader import merge_files
from wse_settings.sections import LoggingSettings, PostgresSettings
from wse_settings.snapshot import MASK, snapshot

COMMON = """
postgres:
  host: localhost
  port: 5432
  database: wiki
  user: wiki
  password: ${PG_PASSWORD}
  pool_min_size: 1
  pool_max_size: 5
  connect_timeout_s: 5
  statement_timeout_ms: 30000
  slow_query_ms: 500
logging:
  level: INFO
  format: json
unused_by_demo:
  anything: 1
"""

DEMO = """
postgres:
  pool_max_size: 7
demo:
  limit: 3
  title: hello
"""

SECRET = "s3cr3t-value"


class DemoSection(SettingsModel):
    limit: int = Field(ge=1, le=10)
    title: str


class DemoSettings(SettingsModel):
    postgres: PostgresSettings
    logging: LoggingSettings
    demo: DemoSection


@pytest.fixture
def config_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "config"
    folder.mkdir()
    (folder / "common.yaml").write_text(COMMON, encoding="utf-8")
    (folder / "demo.yaml").write_text(DEMO, encoding="utf-8")
    return folder


def load(config_dir: Path, **env: str) -> DemoSettings:
    return load_settings("demo", DemoSettings, config_dir=config_dir, environ={"PG_PASSWORD": SECRET, **env}).settings


def test_resolution_order_common_then_service_then_env(config_dir: Path) -> None:
    loaded = load_settings(
        "demo",
        DemoSettings,
        config_dir=config_dir,
        environ={"PG_PASSWORD": SECRET, "DEMO__DEMO__LIMIT": "9"},
    )

    assert loaded.settings.postgres.host == "localhost"  # common
    assert loaded.settings.postgres.pool_max_size == 7  # service переопределяет common
    assert loaded.settings.demo.limit == 9  # env переопределяет service
    assert loaded.sources["postgres.host"].kind is SourceKind.COMMON
    assert loaded.sources["postgres.pool_max_size"].kind is SourceKind.SERVICE
    assert str(loaded.sources["demo.limit"]) == "env:DEMO__DEMO__LIMIT"


def test_hyphenated_service_name_maps_to_env_prefix(config_dir: Path) -> None:
    (config_dir / "search-api.yaml").write_text(DEMO, encoding="utf-8")
    loaded = load_settings(
        "search-api",
        DemoSettings,
        config_dir=config_dir,
        environ={"PG_PASSWORD": SECRET, "SEARCH_API__DEMO__TITLE": "from env"},
    )
    assert loaded.settings.demo.title == "from env"


def test_sections_of_common_not_declared_by_the_service_are_ignored(config_dir: Path) -> None:
    data, _ = merge_files("demo", DemoSettings, config_dir)
    assert "unused_by_demo" not in data


def test_placeholder_is_substituted_from_environment(config_dir: Path) -> None:
    assert load(config_dir).postgres.password.get_secret_value() == SECRET


def test_missing_placeholder_variable_names_file_and_key(config_dir: Path) -> None:
    with pytest.raises(ConfigError, match=r"common\.yaml: postgres\.password: environment variable PG_PASSWORD"):
        load_settings("demo", DemoSettings, config_dir=config_dir, environ={})


def test_unknown_key_in_service_file_is_an_error(config_dir: Path) -> None:
    (config_dir / "demo.yaml").write_text(DEMO + "  colour: red\n", encoding="utf-8")
    with pytest.raises(ConfigError, match=r"demo\.yaml: demo\.colour: Extra inputs are not permitted"):
        load(config_dir)


def test_out_of_range_value_from_env_names_the_variable(config_dir: Path) -> None:
    with pytest.raises(ConfigError, match=r"env:DEMO__DEMO__LIMIT: demo\.limit"):
        load(config_dir, DEMO__DEMO__LIMIT="99")


def test_unknown_env_key_with_service_prefix_is_an_error(config_dir: Path) -> None:
    with pytest.raises(ConfigError, match=r"env:DEMO__DEMO__TYPO: demo\.typo"):
        load(config_dir, DEMO__DEMO__TYPO="x")


@pytest.mark.parametrize("name", ["DEMO__", "DEMO__DEMO__", "DEMO____LIMIT"])
def test_malformed_env_name_is_an_error(config_dir: Path, name: str) -> None:
    with pytest.raises(ConfigError, match="expected DEMO__<SECTION>__<KEY>"):
        load(config_dir, **{name: "1"})


def test_missing_service_file_is_an_error(config_dir: Path) -> None:
    with pytest.raises(ConfigError, match=r"other\.yaml: file not found"):
        load_settings("other", DemoSettings, config_dir=config_dir, environ={"PG_PASSWORD": SECRET})


def test_invalid_yaml_is_an_error(config_dir: Path) -> None:
    (config_dir / "demo.yaml").write_text("demo: [unclosed\n", encoding="utf-8")
    with pytest.raises(ConfigError, match=r"demo\.yaml: invalid YAML"):
        load(config_dir)


def test_value_cannot_replace_a_section(config_dir: Path) -> None:
    with pytest.raises(ConfigError, match=r"env:DEMO__DEMO: demo: is a section, cannot be replaced by a value"):
        load(config_dir, DEMO__DEMO="flat")


def test_missing_keys_lists_fields_not_written_in_files(config_dir: Path) -> None:
    (config_dir / "demo.yaml").write_text("demo:\n  limit: 3\n", encoding="utf-8")
    data, _ = merge_files("demo", DemoSettings, config_dir)
    assert missing_keys(DemoSettings, data) == ["demo.title"]


def test_snapshot_masks_secrets_and_shows_sources(config_dir: Path) -> None:
    loaded = load_settings("demo", DemoSettings, config_dir=config_dir, environ={"PG_PASSWORD": SECRET})
    rows = {row.key: row for row in snapshot(loaded)}

    assert rows["postgres.password"].value == MASK
    assert rows["postgres.pool_max_size"].source == "demo.yaml"
    assert rows["logging.level"].value == "INFO"
    assert all(SECRET not in row.value for row in rows.values())


def test_cli_show_prints_values_with_sources_and_masks_secrets(
    config_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("PG_PASSWORD", SECRET)
    monkeypatch.setattr(settings_cli, "schema_for", lambda _service: DemoSettings)

    code = settings_cli.main(["show", "--service", "demo", "--config-dir", str(config_dir)])

    out = capsys.readouterr().out
    assert code == 0
    assert "[common.yaml]" in out
    assert "[demo.yaml]" in out
    assert MASK in out
    assert SECRET not in out


def test_cli_returns_2_on_configuration_error(
    config_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("PG_PASSWORD", raising=False)
    monkeypatch.setattr(settings_cli, "schema_for", lambda _service: DemoSettings)

    code = settings_cli.main(["show", "--service", "demo", "--config-dir", str(config_dir)])

    assert code == 2
    assert "PG_PASSWORD" in capsys.readouterr().err


def test_find_config_dir_prefers_environment_variable(config_dir: Path) -> None:
    assert find_config_dir({"WSE_CONFIG_DIR": str(config_dir)}) == config_dir


def test_find_config_dir_walks_up_from_start(config_dir: Path) -> None:
    nested = config_dir.parent / "a" / "b"
    nested.mkdir(parents=True)
    assert find_config_dir({}, start=nested) == config_dir.resolve()


def test_find_config_dir_rejects_folder_without_common(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match=r"WSE_CONFIG_DIR=.*common\.yaml not found"):
        find_config_dir({"WSE_CONFIG_DIR": str(tmp_path)})


def test_env_override_wins_over_an_unresolvable_placeholder(config_dir: Path) -> None:
    loaded = load_settings(
        "demo", DemoSettings, config_dir=config_dir, environ={"DEMO__POSTGRES__PASSWORD": "from-env"}
    )
    assert loaded.settings.postgres.password.get_secret_value() == "from-env"
    assert str(loaded.sources["postgres.password"]) == "env:DEMO__POSTGRES__PASSWORD"


def test_env_value_is_never_treated_as_a_placeholder(config_dir: Path) -> None:
    assert load(config_dir, DEMO__DEMO__TITLE="${NOT_EXPANDED}").demo.title == "${NOT_EXPANDED}"


def test_empty_section_in_service_file_is_an_error(config_dir: Path) -> None:
    (config_dir / "demo.yaml").write_text(DEMO + "logging: {}\n", encoding="utf-8")
    with pytest.raises(ConfigError, match=r"demo\.yaml: logging: empty section"):
        load(config_dir)


@pytest.mark.parametrize("placeholder", ["${pg_password}", "${PG-PASSWORD}", "${PG_PASSWORD"])
def test_malformed_placeholder_is_an_error(config_dir: Path, placeholder: str) -> None:
    (config_dir / "common.yaml").write_text(COMMON.replace("${PG_PASSWORD}", placeholder), encoding="utf-8")
    with pytest.raises(ConfigError, match=r"common\.yaml: postgres\.password: malformed placeholder"):
        load(config_dir)


def test_pool_min_size_above_max_is_an_error(config_dir: Path) -> None:
    with pytest.raises(ConfigError, match=r"postgres: .*pool_min_size \(9\) must not exceed pool_max_size \(7\)"):
        load(config_dir, DEMO__POSTGRES__POOL_MIN_SIZE="9")


def test_snapshot_masks_credentials_inside_urls(config_dir: Path) -> None:
    loaded = load_settings(
        "demo",
        DemoSettings,
        config_dir=config_dir,
        environ={"PG_PASSWORD": SECRET, "DEMO__DEMO__TITLE": "http://u:pw@h/x"},
    )
    rows = {row.key: row for row in snapshot(loaded)}
    assert rows["demo.title"].value == f"http://{MASK}@h/x"
    assert rows["demo.title"].source == "env:DEMO__DEMO__TITLE"


class ListSection(SettingsModel):
    names: list[str]
    weights: dict[str, float]
    title: str


class ListSettings(SettingsModel):
    lists: ListSection


@pytest.fixture
def list_config_dir(config_dir: Path) -> Path:
    (config_dir / "lists.yaml").write_text("lists:\n  names: [a]\n  weights: {a: 1}\n  title: t\n", encoding="utf-8")
    return config_dir


def load_lists(config_dir: Path, **env: str) -> ListSection:
    return load_settings("lists", ListSettings, config_dir=config_dir, environ=env).settings.lists


def test_env_list_and_mapping_values_are_json(list_config_dir: Path) -> None:
    lists = load_lists(list_config_dir, LISTS__LISTS__NAMES='["x", "y"]', LISTS__LISTS__WEIGHTS='{"b": 2.5}')
    assert (lists.names, lists.weights) == (["x", "y"], {"b": 2.5})


@pytest.mark.parametrize("value", ["[not json", "{also not", "plain", "5", "null", "true", '["valid"]', '{"a": 1}'])
def test_env_scalars_and_invalid_json_stay_strings(list_config_dir: Path, value: str) -> None:
    """Скалярный ключ (а тем более пароль) никогда не разбирается как JSON, даже если значение — валидный JSON."""
    assert load_lists(list_config_dir, LISTS__LISTS__TITLE=value).title == value


def test_env_invalid_json_list_names_the_variable(list_config_dir: Path) -> None:
    with pytest.raises(ConfigError, match=r"env:LISTS__LISTS__NAMES: lists\.names"):
        load_lists(list_config_dir, LISTS__LISTS__NAMES="[x, y]")

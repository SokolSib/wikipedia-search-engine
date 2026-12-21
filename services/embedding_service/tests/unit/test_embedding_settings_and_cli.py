"""Настройки из конфига репозитория и коды выхода CLI (без модели и без сервера)."""

from __future__ import annotations

import subprocess
import sys

import pytest
from wse_embedding_service.host import cli
from wse_embedding_service.host.settings import SERVICE_NAME, EmbeddingServiceSettings
from wse_settings import ConfigError, load_settings


def settings(env: dict[str, str] | None = None) -> EmbeddingServiceSettings:
    return load_settings(SERVICE_NAME, EmbeddingServiceSettings, environ=env or {}).settings


def test_defaults_are_the_assignment() -> None:
    model = settings().model

    assert model.name == "sentence-transformers/all-MiniLM-L6-v2"
    assert model.expected_dims == 384
    assert model.normalize  # D-go4-3 A
    assert len(model.revision) == 40  # запиненные веса


@pytest.mark.parametrize(
    ("key", "value"),
    [("MODEL__REVISION", "main"), ("MODEL__EXPECTED_DIMS", "0"), ("MODEL__DEVICE", "cuda"), ("SERVER__PORT", "0")],
)
def test_invalid_values_stop_the_start(key: str, value: str) -> None:
    with pytest.raises(ConfigError):
        settings({f"EMBEDDING_SERVICE__{key}": value})


@pytest.mark.parametrize(
    ("chars", "mb", "fits"),
    [
        ("20000", "1", True),
        ("262140", "1", True),
        ("262144", "1", False),
        ("1000000", "4", True),
        ("1000000", "3", False),
    ],
)
def test_an_accepted_text_always_fits_a_grpc_message(chars: str, mb: str, fits: bool) -> None:
    # 4 байта UTF-8 на символ в худшем случае + обрамление запроса должны уместиться в grpc_max_message_mb.
    env = {"EMBEDDING_SERVICE__SERVER__MAX_TEXT_CHARS": chars, "EMBEDDING_SERVICE__SERVER__GRPC_MAX_MESSAGE_MB": mb}
    if fits:
        assert settings(env).server.max_text_chars == int(chars)
    else:
        with pytest.raises(ConfigError, match="grpc_max_message_mb"):
            settings(env)


def test_config_error_exits_2(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EMBEDDING_SERVICE__MODEL__EXPECTED_DIMS", "zero")

    assert cli.main(["serve"]) == 2


@pytest.mark.parametrize("argv", [["health"], ["embed", "text"]])
def test_client_commands_exit_1_without_a_server(monkeypatch: pytest.MonkeyPatch, argv: list[str]) -> None:
    monkeypatch.setenv("EMBEDDING_SERVICE__SERVER__PORT", "1")  # там никто не слушает

    assert cli.main(argv) == 1


def test_client_commands_do_not_import_the_model_stack() -> None:
    # docker HEALTHCHECK запускает `health` каждые 10 s: импорт torch там стоит секунд и сотен MB.
    # Свежий интерпретатор: другие тесты этой сессии могли уже импортировать torch.
    code = "import sys, wse_embedding_service.host.cli; print(sorted({'torch', 'sentence_transformers', 'transformers'} & set(sys.modules)))"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True, timeout=60)  # noqa: S603 - фиксированный код, наш интерпретатор

    assert result.stdout.strip() == "[]"


@pytest.mark.parametrize(
    ("listen", "dial"),
    [("0.0.0.0", "127.0.0.1"), ("::", "127.0.0.1"), ("10.1.2.3", "10.1.2.3"), ("::1", "[::1]"), ("host", "host")],  # noqa: S104
)
def test_client_commands_dial_the_listen_address(listen: str, dial: str) -> None:
    assert cli._client_host(listen) == dial

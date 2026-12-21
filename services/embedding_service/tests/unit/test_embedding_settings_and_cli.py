"""Settings of the repository config and the CLI exit codes (no model, no server)."""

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
    assert len(model.revision) == 40  # pinned weights


@pytest.mark.parametrize(
    ("key", "value"),
    [("MODEL__REVISION", "main"), ("MODEL__EXPECTED_DIMS", "0"), ("MODEL__DEVICE", "cuda"), ("SERVER__PORT", "0")],
)
def test_invalid_values_stop_the_start(key: str, value: str) -> None:
    with pytest.raises(ConfigError):
        settings({f"EMBEDDING_SERVICE__{key}": value})


def test_config_error_exits_2(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EMBEDDING_SERVICE__MODEL__EXPECTED_DIMS", "zero")

    assert cli.main(["serve"]) == 2


@pytest.mark.parametrize("argv", [["health"], ["embed", "text"]])
def test_client_commands_exit_1_without_a_server(monkeypatch: pytest.MonkeyPatch, argv: list[str]) -> None:
    monkeypatch.setenv("EMBEDDING_SERVICE__SERVER__PORT", "1")  # nothing listens there

    assert cli.main(argv) == 1


def test_client_commands_do_not_import_the_model_stack() -> None:
    # docker HEALTHCHECK runs `health` every 10 s: importing torch there costs seconds and hundreds of MB.
    # A fresh interpreter: other tests of this session may already have imported torch.
    code = "import sys, wse_embedding_service.host.cli; print(sorted({'torch', 'sentence_transformers', 'transformers'} & set(sys.modules)))"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True, timeout=60)  # noqa: S603 - fixed code, our interpreter

    assert result.stdout.strip() == "[]"


@pytest.mark.parametrize(
    ("listen", "dial"),
    [("0.0.0.0", "127.0.0.1"), ("::", "127.0.0.1"), ("10.1.2.3", "10.1.2.3"), ("::1", "[::1]"), ("host", "host")],  # noqa: S104
)
def test_client_commands_dial_the_listen_address(listen: str, dial: str) -> None:
    assert cli._client_host(listen) == dial

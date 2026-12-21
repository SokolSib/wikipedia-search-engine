"""docker-compose.yml is checked by CI only with docker; this catches YAML and path mistakes locally too."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_compose_file_parses_and_dockerfiles_exist() -> None:
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    assert {"postgres", "elasticsearch", "search-api"} <= set(compose["services"])
    for name, service in compose["services"].items():
        build = service.get("build")
        if build:
            assert (ROOT / build["context"] / build["dockerfile"]).is_file(), name
    used = {volume.split(":")[0] for service in compose["services"].values() for volume in service.get("volumes", [])}
    assert {v for v in used if not v.startswith((".", "/"))} <= set(compose["volumes"])


@pytest.mark.parametrize(("service", "env"), [("indexer", "INDEXER"), ("search-api", "SEARCH_API")])
def test_clients_reach_the_embedding_service_on_its_configured_port(service: str, env: str) -> None:
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    port = yaml.safe_load((ROOT / "config" / "embedding-service.yaml").read_text(encoding="utf-8"))["server"]["port"]
    client = compose["services"][service]

    assert client["environment"][f"{env}__EMBEDDING__ADDRESS"] == f"embedding-service:{port}"
    # the indexer cannot work without vectors; search-api starts anyway, /search must not wait for the model (D44)
    expected = "service_healthy" if service == "indexer" else "service_started"
    assert client["depends_on"]["embedding-service"]["condition"] == expected


def test_indexer_reaches_the_embedding_service_on_its_configured_port() -> None:
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    port = yaml.safe_load((ROOT / "config" / "embedding-service.yaml").read_text(encoding="utf-8"))["server"]["port"]
    services = compose["services"]
    indexer = services["indexer"]

    assert indexer["environment"]["INDEXER__EMBEDDING__ADDRESS"] == f"embedding-service:{port}"
    assert indexer["depends_on"]["embedding-service"]["condition"] == "service_healthy"
    assert f"{port}:{port}" in services["embedding-service"]["ports"]

"""docker-compose.yml проверяется в CI только с docker; этот тест ловит ошибки YAML и путей и локально."""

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
    # indexer не может работать без векторов; search-api стартует в любом случае, /search не должен ждать модель (D44)
    expected = "service_healthy" if service == "indexer" else "service_started"
    assert client["depends_on"]["embedding-service"]["condition"] == expected


def test_indexer_reaches_the_embedding_service_on_its_configured_port() -> None:
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    port = yaml.safe_load((ROOT / "config" / "embedding-service.yaml").read_text(encoding="utf-8"))["server"]["port"]
    services = compose["services"]
    indexer = services["indexer"]

    assert indexer["environment"]["INDEXER__EMBEDDING__ADDRESS"] == f"embedding-service:{port}"
    assert indexer["depends_on"]["embedding-service"]["condition"] == "service_healthy"
    # публикуется только на loopback: Elasticsearch и стек работают без security (D51)
    assert f"127.0.0.1:{port}:{port}" in services["embedding-service"]["ports"]


def test_web_proxies_api_to_search_api_on_its_configured_port() -> None:
    """UI обращается только к /api (D-go6-2 A); nginx должен указывать на порт, который search-api реально слушает."""
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    port = yaml.safe_load((ROOT / "config" / "search-api.yaml").read_text(encoding="utf-8"))["server"]["port"]
    nginx = (ROOT / "web" / "nginx" / "default.conf").read_text(encoding="utf-8")

    assert f"set $search_api http://search-api:{port};" in nginx
    assert "resolver 127.0.0.11" in nginx  # пересозданный контейнер search-api находится снова
    assert compose["services"]["web"]["depends_on"]["search-api"]["condition"] == "service_started"
    assert (ROOT / "web" / "Dockerfile.dockerignore").is_file()  # корневой .dockerignore исключает web/


def test_every_published_port_is_loopback_only() -> None:
    """Elasticsearch работает без security: ничто из стека не должно слушать LAN (D51)."""
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    published = [port for service in compose["services"].values() for port in service.get("ports", [])]
    assert published
    assert all(str(port).startswith("127.0.0.1:") for port in published), published

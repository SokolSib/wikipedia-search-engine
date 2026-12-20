"""Settings schemas are registered by each application through the ``wse.settings`` entry point group.

``pyproject.toml`` of an application::

    [project.entry-points."wse.settings"]
    search-api = "wse_search_api.host.settings:SearchApiSettings"
"""

from __future__ import annotations

from importlib.metadata import entry_points

from wse_settings.loader import ConfigError, SettingsModel

ENTRY_POINT_GROUP = "wse.settings"


def discover_schemas() -> dict[str, type[SettingsModel]]:
    schemas: dict[str, type[SettingsModel]] = {}
    for entry in entry_points(group=ENTRY_POINT_GROUP):
        schema = entry.load()
        if not (isinstance(schema, type) and issubclass(schema, SettingsModel)):
            raise ConfigError(f"entry point {entry.name} = {entry.value}: not a SettingsModel subclass")
        schemas[entry.name] = schema
    return dict(sorted(schemas.items()))


def schema_for(service: str) -> type[SettingsModel]:
    schemas = discover_schemas()
    if service not in schemas:
        known = ", ".join(schemas) or "none"
        raise ConfigError(f"unknown service '{service}' (registered: {known})")
    return schemas[service]

"""Settings schema of the migrations application: ``config/common.yaml`` + ``config/migrations.yaml``."""

from __future__ import annotations

from pydantic import Field
from wse_settings import SettingsModel
from wse_settings.sections import LoggingSettings, PostgresSettings

SERVICE_NAME = "migrations"


class MigrationsSection(SettingsModel):
    lock_timeout_s: int = Field(ge=1, le=600)


class MigrationsSettings(SettingsModel):
    postgres: PostgresSettings
    logging: LoggingSettings
    migrations: MigrationsSection

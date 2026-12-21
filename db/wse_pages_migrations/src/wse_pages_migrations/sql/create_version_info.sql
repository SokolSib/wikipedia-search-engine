-- Таблица версий раннера миграций (аналог VersionInfo во FluentMigrator).
-- checksum: sha256 скрипта миграции; применённую миграцию никогда нельзя править (verify).
CREATE TABLE IF NOT EXISTS public.version_info (
    version     BIGINT      PRIMARY KEY,
    description TEXT        NOT NULL,
    applied_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    checksum    TEXT        NOT NULL
);

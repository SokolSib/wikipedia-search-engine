-- Version table of the migration runner (analogue of FluentMigrator VersionInfo).
-- checksum: sha256 of the migration script; an applied migration must never be edited (verify).
CREATE TABLE IF NOT EXISTS public.version_info (
    version     BIGINT      PRIMARY KEY,
    description TEXT        NOT NULL,
    applied_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    checksum    TEXT        NOT NULL
);

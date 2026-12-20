-- status / verify must not create anything: check whether the version table exists.
SELECT to_regclass('public.version_info') IS NOT NULL AS exists;

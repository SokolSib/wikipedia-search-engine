-- Applied migrations in order.
SELECT version, description, applied_at, checksum
FROM public.version_info
ORDER BY version;

-- status / verify не должны ничего создавать: проверить, существует ли таблица версий.
SELECT to_regclass('public.version_info') IS NOT NULL AS exists;

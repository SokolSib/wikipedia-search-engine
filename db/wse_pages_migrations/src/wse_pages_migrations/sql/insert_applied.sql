-- Записать миграцию в той же транзакции, что и её изменения.
INSERT INTO public.version_info (version, description, checksum)
VALUES (%(version)s, %(description)s, %(checksum)s);

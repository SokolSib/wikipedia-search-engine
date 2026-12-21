-- Сохранить скачанную страницу один раз: канонический URL уникален, повторная вставка ничего не делает
-- (идемпотентный crawler).
-- created_at — TIMESTAMP (как в задании) и хранит UTC.
INSERT INTO pages (url, title, html, status, created_at)
VALUES (%(url)s, %(title)s, %(html)s, %(status)s, now() AT TIME ZONE 'UTC')
ON CONFLICT (url) DO NOTHING
RETURNING id;

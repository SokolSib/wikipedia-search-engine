-- Store a downloaded page once: the canonical URL is unique, a repeated insert is a no-op (idempotent crawler).
-- created_at is TIMESTAMP (as in the assignment) and holds UTC.
INSERT INTO pages (url, title, html, status, created_at)
VALUES (%(url)s, %(title)s, %(html)s, %(status)s, now() AT TIME ZONE 'UTC')
ON CONFLICT (url) DO NOTHING
RETURNING id;

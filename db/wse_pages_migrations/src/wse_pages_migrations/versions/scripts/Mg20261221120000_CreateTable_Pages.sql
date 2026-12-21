-- Таблица pages: страницы Википедии, скачанные crawler; единственное место, где хранится HTML (ограничение курса 2).
-- Колонки ровно из задания курса (решение владельца go-1 D-go1-1 A):
--   url        канонический URL статьи (<link rel="canonical">), уникальный -> без дублей, ON CONFLICT (url) DO NOTHING;
--   title      текст h1#firstHeading;
--   status     HTTP-статус сохранённого ответа;
--   created_at время скачивания в UTC (TIMESTAMP без часового пояса, как в задании; пишет crawler).
CREATE TABLE pages (
    id          BIGSERIAL PRIMARY KEY,
    url         TEXT UNIQUE NOT NULL,
    title       TEXT,
    html        TEXT NOT NULL,
    status      INTEGER,
    created_at  TIMESTAMP
);

COMMENT ON TABLE pages IS 'Wikipedia pages downloaded by the crawler (HTML source of truth)';
COMMENT ON COLUMN pages.url IS 'Canonical article URL';
COMMENT ON COLUMN pages.created_at IS 'Download time, UTC';

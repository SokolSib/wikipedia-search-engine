-- Table pages: Wikipedia pages downloaded by the crawler; the only place where HTML is stored (course constraint 2).
-- Columns are exactly the ones of the course assignment (owner decision go-1 D-go1-1 A):
--   url        canonical article URL (<link rel="canonical">), unique -> no duplicates, ON CONFLICT (url) DO NOTHING;
--   title      text of h1#firstHeading;
--   status     HTTP status of the stored response;
--   created_at time of download in UTC (TIMESTAMP without time zone, as in the assignment; written by the crawler).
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

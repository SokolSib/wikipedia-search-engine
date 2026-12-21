-- Stored HTML of one page: links of known pages are read from PostgreSQL, never downloaded again.
SELECT html
FROM pages
WHERE url = %(url)s;

-- Next portion of stored pages for the indexer (keyset pagination by id: stable order, bounded memory).
-- Only successful downloads are indexed; columns are listed explicitly (no SELECT *).
SELECT id, url, title, html
FROM pages
WHERE status = 200
  AND id > %(after_id)s
ORDER BY id
LIMIT %(limit)s;

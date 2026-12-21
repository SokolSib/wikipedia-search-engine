-- Next portion of stored pages for the indexer (keyset pagination by id: stable order, bounded memory).
-- Only successful downloads (any 2xx, as the crawler stores them) are indexed; columns are listed explicitly (no SELECT *).
SELECT id, url, title, html
FROM pages
WHERE status BETWEEN 200 AND 299
  AND id > %(after_id)s
ORDER BY id
LIMIT %(limit)s;

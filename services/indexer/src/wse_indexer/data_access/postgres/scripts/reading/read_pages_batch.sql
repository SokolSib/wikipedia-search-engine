-- Следующая порция сохранённых страниц для индексатора (keyset pagination по id: стабильный порядок,
-- ограниченная память). Индексируются только успешные загрузки (любой 2xx, как их сохраняет краулер);
-- колонки перечислены явно (без SELECT *).
SELECT id, url, title, html
FROM pages
WHERE status BETWEEN 200 AND 299
  AND id > %(after_id)s
ORDER BY id
LIMIT %(limit)s;

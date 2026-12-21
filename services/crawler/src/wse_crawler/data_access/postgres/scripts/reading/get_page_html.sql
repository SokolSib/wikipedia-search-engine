-- Сохранённый HTML одной страницы: ссылки известных страниц читаются из PostgreSQL, повторно не скачиваются.
SELECT html
FROM pages
WHERE url = %(url)s;

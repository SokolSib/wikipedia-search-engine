-- Один прогон индексатора за раз: advisory lock уровня транзакции, снимается при commit/rollback
-- (и если процесс умер). Ключ = hashtext('wse-indexer'); второй прогон получает false и останавливается,
-- а не гонится за версию индекса и alias.
SELECT pg_try_advisory_xact_lock(hashtext('wse-indexer')) AS locked;

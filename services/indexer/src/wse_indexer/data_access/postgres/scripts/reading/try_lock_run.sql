-- One indexer run at a time: transaction-level advisory lock, released on commit/rollback (also if the process dies).
-- Key = hashtext('wse-indexer'); a second run gets false and stops instead of racing for the index version and alias.
SELECT pg_try_advisory_xact_lock(hashtext('wse-indexer')) AS locked;

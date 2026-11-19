-- SYS-118 (#295, ADR-009): one entity per ticker, so a second entity for a ticker cannot come back
-- after SYS-117's merge and SYS-215's clear. Partial: most entities have no ticker.
-- Fails (and scripts/migrate.py does not record it) while any ticker is still held twice; run
-- scripts/merge_entities.py --apply first.
--
-- Usage (prefer scripts/migrate.py):
--   psql -U postgres -d newsaggregator -f scripts/migrate_entities_ticker_uq.sql

CREATE UNIQUE INDEX IF NOT EXISTS entities_ticker_uq ON entities (ticker) WHERE ticker IS NOT NULL;

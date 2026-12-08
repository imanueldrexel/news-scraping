-- SYS-221 (#491, ADR-009): entity links migration A2 of three. The per-article state of the link job
-- extract_links (SYS-122): done, attempts and the last error, the poison-pill pattern of SYS-19, so an
-- article whose reply never parses stops being re-sent. The entity_links view is SYS-125's; the signal
-- tables are migration A3.
--
-- Idempotent. Usage (prefer scripts/migrate.py):
--   psql -U postgres -d newsaggregator -f scripts/migrate_entity_links_a2.sql

ALTER TABLE articles ADD COLUMN IF NOT EXISTS links_extracted BOOLEAN NOT NULL DEFAULT false;
ALTER TABLE articles ADD COLUMN IF NOT EXISTS links_extract_attempts INT NOT NULL DEFAULT 0;
ALTER TABLE articles ADD COLUMN IF NOT EXISTS last_link_error TEXT;

CREATE INDEX IF NOT EXISTS idx_articles_links_queue ON articles (articles_id) WHERE NOT links_extracted;

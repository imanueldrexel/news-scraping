-- SYS-389 (#791, ADR-058): a past survivor can be merged away. The ledger keeps its survivor_id as history
-- (undo depends on it), so the foreign key goes; the partial index finds the open merge that took an entity away.
-- Idempotent. Usage (prefer scripts/migrate.py):
--   psql -U postgres -d newsaggregator -f scripts/migrate_entity_merges_past_survivor.sql
ALTER TABLE entity_merges DROP CONSTRAINT IF EXISTS entity_merges_survivor_id_fkey;
CREATE INDEX IF NOT EXISTS entity_merges_merged_id
    ON entity_merges (((merged_entity->>'entity_id')::bigint)) WHERE undone_at IS NULL;

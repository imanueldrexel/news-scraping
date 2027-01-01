-- SYS-327 (#688, ADR-043): add events.origin_kind with strict CHECK constraint
-- separating ('scoop', 'wire', 'pr_blast', 'organic').
--
-- Idempotent. Usage (prefer scripts/migrate.py):
--   psql -U postgres -d newsaggregator_test -f scripts/migrate_events_origin_kind.sql

ALTER TABLE events
    ADD COLUMN IF NOT EXISTS origin_kind TEXT;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'events_origin_kind_check'
          AND conrelid = 'events'::regclass
    ) THEN
        ALTER TABLE events
            ADD CONSTRAINT events_origin_kind_check
            CHECK (origin_kind IS NULL OR origin_kind IN ('scoop', 'wire', 'pr_blast', 'organic'));
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_events_origin_kind
    ON events (origin_kind)
    WHERE origin_kind IS NOT NULL;

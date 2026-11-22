-- SYS-228 (#500, ADR-034 §8): the co-mention pairs the /entitas rail reads, rebuilt nightly by
-- core/comentions.py from the last 90 days of entity_mentions. One row per unordered pair
-- (entity_a < entity_b) with >= 3 shared articles and >= 2 outlets, ranked by NPMI. The table is
-- replaced whole in one transaction; a merged-away entity's rows go with it (ON DELETE CASCADE)
-- until the next build.
--
-- Idempotent. Usage (prefer scripts/migrate.py):
--   psql -U postgres -d newsaggregator -f scripts/migrate_entity_comentions.sql

CREATE TABLE IF NOT EXISTS entity_comentions (
    entity_a    BIGINT           NOT NULL REFERENCES entities (entity_id) ON DELETE CASCADE,
    entity_b    BIGINT           NOT NULL REFERENCES entities (entity_id) ON DELETE CASCADE,
    n_articles  INT              NOT NULL,
    n_outlets   INT              NOT NULL,
    npmi        DOUBLE PRECISION NOT NULL,
    built_at    TIMESTAMP        NOT NULL DEFAULT NOW(),
    PRIMARY KEY (entity_a, entity_b),
    CHECK (entity_a < entity_b)
);

CREATE INDEX IF NOT EXISTS idx_entity_comentions_b ON entity_comentions (entity_b);

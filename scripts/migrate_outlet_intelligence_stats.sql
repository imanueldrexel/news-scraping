-- SYS-328 (#689, ADR-043): nightly beat-stratified first-mover, follower echo graph,
-- and empirical 38-portal authority scorecard.
-- Idempotent. Usage (prefer scripts/migrate.py):
--   psql -U postgres -d newsaggregator -f scripts/migrate_outlet_intelligence_stats.sql

CREATE TABLE IF NOT EXISTS outlet_intelligence_stats (
    as_of               DATE             NOT NULL,
    source              TEXT             NOT NULL,
    beat                TEXT             NOT NULL,
    events_participated INT              NOT NULL DEFAULT 0,
    first_mover_wins    INT              NOT NULL DEFAULT 0,
    first_mover_rate    DOUBLE PRECISION NOT NULL DEFAULT 0.0
        CHECK (first_mover_rate >= 0.0 AND first_mover_rate <= 1.0),
    exclusivity_rate    DOUBLE PRECISION NOT NULL DEFAULT 0.0
        CHECK (exclusivity_rate >= 0.0 AND exclusivity_rate <= 1.0),
    follower_out_edges  JSONB            NOT NULL DEFAULT '{}'::jsonb,
    empirical_authority DOUBLE PRECISION NOT NULL
        CHECK (empirical_authority >= 0.0 AND empirical_authority <= 1.0),
    timestamp_excluded  BOOLEAN          NOT NULL DEFAULT false,
    PRIMARY KEY (as_of, source, beat)
);

CREATE INDEX IF NOT EXISTS idx_outlet_intelligence_stats_source_asof
    ON outlet_intelligence_stats (source, as_of DESC);

CREATE INDEX IF NOT EXISTS idx_outlet_intelligence_stats_asof_beat
    ON outlet_intelligence_stats (as_of, beat);

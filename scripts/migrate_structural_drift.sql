-- SYS-325 (#686, ADR-042): nightly structural-vs-media gap detector and 14-day structural drift tables.
-- Idempotent. Usage (prefer scripts/migrate.py):
--   psql -U postgres -d newsaggregator -f scripts/migrate_structural_drift.sql

CREATE TABLE IF NOT EXISTS entity_structural_gaps (
    as_of          DATE             NOT NULL,
    entity_a       BIGINT           NOT NULL REFERENCES entities (entity_id) ON DELETE CASCADE,
    entity_b       BIGINT           NOT NULL REFERENCES entities (entity_id) ON DELETE CASCADE,
    gap_kind       TEXT             NOT NULL CHECK (gap_kind IN ('ksei_blind_spot', 'emergent_clique')),
    weight         DOUBLE PRECISION NOT NULL,
    evidence_count INT              NOT NULL,
    PRIMARY KEY (as_of, entity_a, entity_b, gap_kind)
);

CREATE INDEX IF NOT EXISTS idx_entity_structural_gaps_asof_kind
    ON entity_structural_gaps (as_of, gap_kind);

CREATE INDEX IF NOT EXISTS idx_entity_structural_gaps_a_asof
    ON entity_structural_gaps (entity_a, as_of);

CREATE INDEX IF NOT EXISTS idx_entity_structural_gaps_b_asof
    ON entity_structural_gaps (entity_b, as_of);

CREATE TABLE IF NOT EXISTS entity_drift_bridges (
    as_of              DATE     NOT NULL,
    entity_a           BIGINT   NOT NULL REFERENCES entities (entity_id) ON DELETE CASCADE,
    entity_b           BIGINT   NOT NULL REFERENCES entities (entity_id) ON DELETE CASCADE,
    pair_class         TEXT     NOT NULL,
    articles_14d       INT      NOT NULL,
    outlets_14d        INT      NOT NULL,
    sample_sitemap_ids BIGINT[] NOT NULL DEFAULT '{}'::bigint[],
    PRIMARY KEY (as_of, entity_a, entity_b)
);

CREATE INDEX IF NOT EXISTS idx_entity_drift_bridges_asof_class
    ON entity_drift_bridges (as_of, pair_class);

CREATE INDEX IF NOT EXISTS idx_entity_drift_bridges_a_asof
    ON entity_drift_bridges (entity_a, as_of);

CREATE INDEX IF NOT EXISTS idx_entity_drift_bridges_b_asof
    ON entity_drift_bridges (entity_b, as_of);

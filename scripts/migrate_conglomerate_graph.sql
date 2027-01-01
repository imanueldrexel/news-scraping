-- SYS-324 (#685, ADR-042): nightly Leontief effective indirect ownership and separated PPR tables.
-- Idempotent. Usage (prefer scripts/migrate.py):
--   psql -U postgres -d newsaggregator -f scripts/migrate_conglomerate_graph.sql

CREATE TABLE IF NOT EXISTS entity_effective_ownership (
    as_of            DATE             NOT NULL,
    holder_entity_id BIGINT           NOT NULL REFERENCES entities (entity_id) ON DELETE CASCADE,
    target_entity_id BIGINT           NOT NULL REFERENCES entities (entity_id) ON DELETE CASCADE,
    direct_pct       DOUBLE PRECISION NOT NULL,
    effective_pct    DOUBLE PRECISION NOT NULL,
    hop_count        SMALLINT         NOT NULL,
    top_paths        JSONB            NOT NULL DEFAULT '[]'::jsonb,
    is_cycle_member  BOOLEAN          NOT NULL DEFAULT FALSE,
    PRIMARY KEY (as_of, holder_entity_id, target_entity_id)
);

CREATE INDEX IF NOT EXISTS idx_entity_eff_own_target_asof
    ON entity_effective_ownership (target_entity_id, as_of);

CREATE INDEX IF NOT EXISTS idx_entity_eff_own_holder_asof
    ON entity_effective_ownership (holder_entity_id, as_of);

CREATE TABLE IF NOT EXISTS entity_blast_ppr (
    as_of                DATE             NOT NULL,
    seed_entity_id       BIGINT           NOT NULL REFERENCES entities (entity_id) ON DELETE CASCADE,
    neighbor_entity_id   BIGINT           NOT NULL REFERENCES entities (entity_id) ON DELETE CASCADE,
    ppr_ksei             DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    ppr_comention_damped DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    rank_ksei            SMALLINT,
    rank_comention       SMALLINT,
    PRIMARY KEY (as_of, seed_entity_id, neighbor_entity_id)
);

CREATE INDEX IF NOT EXISTS idx_entity_blast_ppr_seed_asof
    ON entity_blast_ppr (seed_entity_id, as_of);

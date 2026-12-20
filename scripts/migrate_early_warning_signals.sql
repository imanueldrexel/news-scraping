-- SYS-330 (#692, ADR-045): Nightly 8-medoid semantic baselines & $0/day Composite EWS signals
-- Idempotent migration; uses PG 12.2 NULL-safe watch_id BIGINT NOT NULL DEFAULT 0 in UNIQUE(watch_id, story_key).

CREATE TABLE IF NOT EXISTS entity_semantic_baselines (
    entity_id    BIGINT NOT NULL REFERENCES entities(entity_id) ON DELETE CASCADE,
    as_of        DATE NOT NULL,
    medoid_idx   SMALLINT NOT NULL,
    vector_fp16  BYTEA NOT NULL,
    sample_count INT NOT NULL,
    PRIMARY KEY (entity_id, as_of, medoid_idx)
);

CREATE INDEX IF NOT EXISTS idx_entity_semantic_baselines_asof
    ON entity_semantic_baselines (as_of);

CREATE TABLE IF NOT EXISTS early_warning_signals (
    signal_id       BIGSERIAL PRIMARY KEY,
    watch_id        BIGINT NOT NULL DEFAULT 0,
    story_key       TEXT NOT NULL,
    entity_id       BIGINT NOT NULL REFERENCES entities(entity_id) ON DELETE CASCADE,
    novelty_z       DOUBLE PRECISION,
    blast_score     DOUBLE PRECISION,
    velocity_groups INT,
    ews_score       DOUBLE PRECISION NOT NULL,
    tier            TEXT NOT NULL CHECK (tier IN ('WATCH', 'ELEVATED', 'CRITICAL')),
    first_seen_at   TIMESTAMPTZ NOT NULL,
    emitted_at      TIMESTAMPTZ,
    UNIQUE (watch_id, story_key)
);

CREATE INDEX IF NOT EXISTS idx_early_warning_signals_entity_seen
    ON early_warning_signals (entity_id, first_seen_at DESC);

CREATE INDEX IF NOT EXISTS idx_early_warning_signals_watch_seen
    ON early_warning_signals (watch_id, first_seen_at DESC);

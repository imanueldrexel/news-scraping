-- SYS-329 (#690, ADR-044): Journalist profiles & beat-reporter intelligence graph tables.
-- Idempotent migration (safe to run multiple times).

CREATE TABLE IF NOT EXISTS journalist_profiles (
    journalist_id BIGSERIAL PRIMARY KEY,
    source TEXT NOT NULL,
    canonical_name TEXT NOT NULL,
    raw_variants TEXT[] NOT NULL DEFAULT '{}'::text[],
    is_desk_or_wire BOOLEAN NOT NULL DEFAULT false,
    articles_90d INT NOT NULL DEFAULT 0,
    first_seen DATE,
    last_seen DATE,
    UNIQUE (source, canonical_name)
);

CREATE INDEX IF NOT EXISTS idx_journalist_profiles_source
    ON journalist_profiles (source);

CREATE INDEX IF NOT EXISTS idx_journalist_profiles_is_desk_or_wire
    ON journalist_profiles (is_desk_or_wire);

CREATE TABLE IF NOT EXISTS journalist_beat_stats (
    as_of DATE NOT NULL,
    journalist_id BIGINT NOT NULL REFERENCES journalist_profiles(journalist_id) ON DELETE CASCADE,
    beat TEXT NOT NULL,
    articles_90d INT NOT NULL DEFAULT 0,
    first_mover_wins INT NOT NULL DEFAULT 0,
    first_mover_eligible INT NOT NULL DEFAULT 0,
    first_mover_rate DOUBLE PRECISION,
    top_entity_ids BIGINT[] NOT NULL DEFAULT '{}'::bigint[],
    outlet_byline_coverage_pct DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (as_of, journalist_id, beat)
);

CREATE INDEX IF NOT EXISTS idx_journalist_beat_stats_asof_beat
    ON journalist_beat_stats (as_of, beat);

CREATE INDEX IF NOT EXISTS idx_journalist_beat_stats_journalist
    ON journalist_beat_stats (journalist_id, as_of);

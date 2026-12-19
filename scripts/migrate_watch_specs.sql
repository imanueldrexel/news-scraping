-- SYS-323 (#684, ADR-042): shared WATCH specification table (watch_id >= 1; 0 reserved as ADR-045 global sentinel).
CREATE TABLE IF NOT EXISTS watch_specs (
    watch_id         BIGSERIAL PRIMARY KEY CHECK (watch_id >= 1),
    slug             TEXT UNIQUE NOT NULL,
    name             TEXT NOT NULL,
    mode             TEXT NOT NULL,
    seed_entity_ids  BIGINT[] NOT NULL,
    expansion_rule   TEXT NOT NULL CHECK (
        expansion_rule IN ('none', 'ksei_20pct', 'w_eff_5pct', 'controllers', 'top_k_comention')
    ),
    facets           JSONB NOT NULL DEFAULT '{}'::jsonb,
    delivery_channel TEXT NOT NULL DEFAULT 'web',
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

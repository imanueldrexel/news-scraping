-- SYS-338 (#702, ADR-051): Monthly KSEI longitudinal ownership diff engine (`ksei_ownership_deltas`).
-- Idempotent migration; $0/day LLM cost derived table.
-- Usage (prefer scripts/migrate.py):
--   psql -U postgres -d newsaggregator -f scripts/migrate_ksei_ownership_deltas.sql

CREATE TABLE IF NOT EXISTS ksei_ownership_deltas (
    delta_id         BIGSERIAL PRIMARY KEY,
    prev_as_of       DATE NOT NULL,
    curr_as_of       DATE NOT NULL,
    holder_entity_id BIGINT NOT NULL REFERENCES entities(entity_id) ON DELETE CASCADE,
    target_entity_id BIGINT NOT NULL REFERENCES entities(entity_id) ON DELETE CASCADE,
    prev_pct         DOUBLE PRECISION NOT NULL,
    curr_pct         DOUBLE PRECISION NOT NULL,
    delta_pct        DOUBLE PRECISION NOT NULL,
    delta_kind       TEXT NOT NULL CHECK (delta_kind IN (
        'new_entry',
        'exit',
        'accumulation',
        'reduction',
        'custodian_shift',
        'group_rewire',
        'seized_stake'
    )),
    news_30d_count   INT NOT NULL,
    is_unreported    BOOLEAN NOT NULL,
    detected_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (prev_as_of, curr_as_of, holder_entity_id, target_entity_id)
);

CREATE INDEX IF NOT EXISTS idx_ksei_ownership_deltas_curr_kind
    ON ksei_ownership_deltas (curr_as_of, delta_kind);

CREATE INDEX IF NOT EXISTS idx_ksei_ownership_deltas_target
    ON ksei_ownership_deltas (target_entity_id, curr_as_of);

CREATE INDEX IF NOT EXISTS idx_ksei_ownership_deltas_holder
    ON ksei_ownership_deltas (holder_entity_id, curr_as_of);

CREATE INDEX IF NOT EXISTS idx_ksei_ownership_deltas_unreported
    ON ksei_ownership_deltas (curr_as_of, is_unreported);

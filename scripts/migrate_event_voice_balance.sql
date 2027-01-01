-- SYS-336 (#700, ADR-049): Event voice-balance tracker & SILENCE_GAP corporate crisis detector
-- Idempotent PostgreSQL 12.2-compatible migration; $0/day LLM cost derived table.

CREATE TABLE IF NOT EXISTS event_voice_balance (
    event_id                 BIGINT NOT NULL REFERENCES events(event_id) ON DELETE CASCADE,
    target_entity_id         BIGINT NOT NULL REFERENCES entities(entity_id) ON DELETE CASCADE,
    self_quote_count         INT NOT NULL,
    regulator_quote_count    INT NOT NULL,
    external_quote_count     INT NOT NULL,
    independent_portal_count INT NOT NULL,
    first_external_at        TIMESTAMPTZ,
    first_self_at            TIMESTAMPTZ,
    silence_gap_hours        DOUBLE PRECISION,
    silence_gap_triggered    BOOLEAN NOT NULL DEFAULT false,
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (event_id, target_entity_id)
);

CREATE INDEX IF NOT EXISTS idx_event_voice_balance_target
    ON event_voice_balance (target_entity_id, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_event_voice_balance_triggered
    ON event_voice_balance (silence_gap_triggered, updated_at DESC);

-- SYS-337 (#701, ADR-050): Multi-profile autonomous briefings schema (PG 12.2 compatible, idempotent).

CREATE TABLE IF NOT EXISTS briefing_profiles (
    profile_id          TEXT PRIMARY KEY,
    name                TEXT NOT NULL,
    watch_id            BIGINT NOT NULL REFERENCES watch_specs(watch_id),
    persona             TEXT NOT NULL CHECK (persona IN ('corpsec_ir','equity_fund','ministry_reg','investigative')),
    delivery_mode       TEXT NOT NULL DEFAULT 'headline_link_only'
                        CHECK (delivery_mode IN ('headline_link_only','private_internal_summary')),
    is_owner_internal   BOOLEAN NOT NULL DEFAULT FALSE,
    legal_clearance_ref TEXT,
    schedule_cron       TEXT NOT NULL,
    channels            TEXT[] NOT NULL,
    output_dir          TEXT NOT NULL,
    enabled             BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT briefing_profiles_summary_clearance_check
        CHECK (delivery_mode = 'headline_link_only' OR is_owner_internal = TRUE OR legal_clearance_ref IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS idx_briefing_profiles_watch
    ON briefing_profiles (watch_id);

CREATE TABLE IF NOT EXISTS event_summaries_cache (
    event_id         BIGINT NOT NULL,
    prompt_version   TEXT NOT NULL,
    summary_text     TEXT NOT NULL,
    numbers_verified BOOLEAN NOT NULL,
    pasal93_clean    BOOLEAN NOT NULL,
    llm_cost_usd     DOUBLE PRECISION NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (event_id, prompt_version)
);

CREATE TABLE IF NOT EXISTS briefing_deliveries (
    delivery_id   BIGSERIAL PRIMARY KEY,
    profile_id    TEXT NOT NULL REFERENCES briefing_profiles(profile_id) ON DELETE CASCADE,
    digest_date   DATE NOT NULL,
    kind          TEXT NOT NULL CHECK (kind IN ('daily_pdf','daily_html','telegram_digest','flash_card')),
    channel       TEXT NOT NULL,
    artifact_path TEXT NOT NULL DEFAULT '',
    status        TEXT NOT NULL,
    delivered_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (profile_id, digest_date, kind, channel, artifact_path)
);

CREATE INDEX IF NOT EXISTS idx_briefing_deliveries_profile_date
    ON briefing_deliveries (profile_id, digest_date DESC);

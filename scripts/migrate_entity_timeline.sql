-- SYS-259 (#549, ADR-036 build lane 1/5): the entity timeline's four tables. Corpus-level events (one row per
-- moment; with no judge yet, every atom is its own moment), the articles in each, the pair-judge cache and the
-- per-entity view /entitas will read. Only `events` and `event_members` are written by SYS-259's nightly job
-- (core/timeline_build.py); the other two are SYS-260 / SYS-261's.
--
-- event_id is never reused (BIGSERIAL; a merged or emptied event is 'retired' and points at its successor).
-- event_members.sitemap_id is unique: an article is in one event. event_pair_verdicts has no FK to sitemaps on
-- purpose: it is a cache and rejections are kept after an article is settled away.
--
-- Idempotent. Usage (prefer scripts/migrate.py):
--   psql -U postgres -d newsaggregator -f scripts/migrate_entity_timeline.sql

CREATE TABLE IF NOT EXISTS events (
    event_id           BIGSERIAL PRIMARY KEY,
    status             TEXT        NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'frozen', 'retired')),
    successor_id       BIGINT      REFERENCES events (event_id),
    first_date         DATE,
    last_date          DATE,
    event_date         DATE,
    label              TEXT,
    label_member_hash  TEXT,
    label_model        TEXT,
    label_refused      BOOLEAN     NOT NULL DEFAULT FALSE,
    n_articles         INT         NOT NULL DEFAULT 0,
    n_canonical        INT         NOT NULL DEFAULT 0,
    n_outlets          INT         NOT NULL DEFAULT 0,
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_events_last_date ON events (last_date);

CREATE TABLE IF NOT EXISTS event_members (
    event_id              BIGINT NOT NULL REFERENCES events (event_id),
    sitemap_id            BIGINT NOT NULL UNIQUE REFERENCES sitemaps (sitemap_id) ON DELETE CASCADE,
    canonical_sitemap_id  BIGINT NOT NULL,
    atom_key              TEXT   NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_event_members_event ON event_members (event_id);

CREATE TABLE IF NOT EXISTS event_pair_verdicts (
    a_sitemap_id    BIGINT      NOT NULL,
    b_sitemap_id    BIGINT      NOT NULL,
    prompt_version  TEXT        NOT NULL,
    verdict         TEXT        NOT NULL CHECK (verdict IN ('same', 'different', 'unsure')),
    orders_agree    BOOLEAN,
    model           TEXT        NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (a_sitemap_id, b_sitemap_id, prompt_version),
    CHECK (a_sitemap_id < b_sitemap_id)
);

CREATE TABLE IF NOT EXISTS entity_events (
    entity_id      BIGINT           NOT NULL REFERENCES entities (entity_id) ON DELETE CASCADE,
    event_id       BIGINT           NOT NULL REFERENCES events (event_id) ON DELETE CASCADE,
    central_count  INT              NOT NULL,
    salience       DOUBLE PRECISION NOT NULL,
    shown          BOOLEAN          NOT NULL DEFAULT FALSE,
    PRIMARY KEY (entity_id, event_id)
);

CREATE INDEX IF NOT EXISTS idx_entity_events_event ON entity_events (event_id);

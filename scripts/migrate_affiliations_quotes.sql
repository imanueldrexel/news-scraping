-- SYS-335 (#699, ADR-049): Executive/spokesperson affiliations & deterministic Indonesian quote attribution
-- Idempotent migration; $0/day LLM cost derived tables.

CREATE TABLE IF NOT EXISTS person_org_affiliations (
    person_entity_id         BIGINT NOT NULL REFERENCES entities(entity_id) ON DELETE CASCADE,
    org_entity_id            BIGINT NOT NULL REFERENCES entities(entity_id) ON DELETE CASCADE,
    role_label               TEXT NOT NULL,
    is_former                BOOLEAN NOT NULL DEFAULT false,
    is_corsec_or_spokesperson BOOLEAN NOT NULL DEFAULT false,
    evidence_count           INT NOT NULL,
    confidence               DOUBLE PRECISION NOT NULL,
    first_seen               DATE,
    last_seen                DATE,
    PRIMARY KEY (person_entity_id, org_entity_id, is_former)
);

CREATE INDEX IF NOT EXISTS idx_person_org_affiliations_org
    ON person_org_affiliations (org_entity_id, is_former);

CREATE INDEX IF NOT EXISTS idx_person_org_affiliations_person
    ON person_org_affiliations (person_entity_id);

CREATE TABLE IF NOT EXISTS article_quotes (
    quote_id           BIGSERIAL PRIMARY KEY,
    sitemap_id         BIGINT NOT NULL REFERENCES sitemaps(sitemap_id) ON DELETE CASCADE,
    event_id           BIGINT,
    speaker_entity_id  BIGINT REFERENCES entities(entity_id) ON DELETE SET NULL,
    speaker_org_id     BIGINT REFERENCES entities(entity_id) ON DELETE SET NULL,
    is_former_speaker  BOOLEAN NOT NULL DEFAULT false,
    quote_text         TEXT NOT NULL,
    quote_5gram_hash   TEXT NOT NULL,
    is_canonical_quote BOOLEAN NOT NULL DEFAULT true,
    quote_verb         TEXT NOT NULL,
    published_at       TIMESTAMPTZ,
    UNIQUE (sitemap_id, quote_5gram_hash)
);

CREATE INDEX IF NOT EXISTS idx_article_quotes_event
    ON article_quotes (event_id);

CREATE INDEX IF NOT EXISTS idx_article_quotes_speaker
    ON article_quotes (speaker_entity_id);

CREATE INDEX IF NOT EXISTS idx_article_quotes_org
    ON article_quotes (speaker_org_id);

CREATE INDEX IF NOT EXISTS idx_article_quotes_published
    ON article_quotes (published_at DESC);

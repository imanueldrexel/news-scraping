-- SYS-115 (#292, ADR-009): entity links migration A1 of three. The anchor (listed_companies and
-- its aliases), the merge ledger (entity_merges, entity_ticker_removals) and the typed links
-- between entities (entity_relations: source 'news' cites an article, 'ksei' an ownership file).
-- Nothing for later milestones: the unique ticker index is SYS-118, the link-job columns and the
-- entity_links view are migration A2, the signal tables A3.
--
-- Idempotent. Usage (prefer scripts/migrate.py):
--   psql -U postgres -d newsaggregator -f scripts/migrate_entity_links_a1.sql

CREATE TABLE IF NOT EXISTS listed_companies (
    ticker         TEXT PRIMARY KEY CHECK (ticker ~ '^[A-Z]{4}$'),
    legal_name     TEXT NOT NULL,
    sector         TEXT,
    listing_date   DATE,
    delisting_date DATE,
    refreshed_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS listed_company_aliases (
    normalized_alias TEXT PRIMARY KEY,           -- one alias, one company
    alias            TEXT NOT NULL,
    ticker           TEXT NOT NULL REFERENCES listed_companies(ticker),
    kind             TEXT NOT NULL CHECK (kind IN ('legal', 'ticker', 'short'))
);

CREATE TABLE IF NOT EXISTS entity_merges (
    merge_id           BIGSERIAL PRIMARY KEY,
    batch_id           TEXT NOT NULL,            -- one --apply run
    survivor_id        BIGINT NOT NULL REFERENCES entities(entity_id),
    merged_entity      JSONB NOT NULL,           -- the merged-away entities row, whole
    repointed_mentions BIGINT[] NOT NULL,
    deleted_mentions   JSONB NOT NULL,           -- whole rows deleted as duplicates
    aliases_added      BIGINT[] NOT NULL,
    survivor_before    JSONB NOT NULL,           -- ticker, counts, first/last seen
    applied_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    undone_at          TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS entity_ticker_removals (   -- tier 3, undoable too
    entity_id  BIGINT NOT NULL REFERENCES entities(entity_id),
    batch_id   TEXT NOT NULL,
    old_ticker TEXT NOT NULL,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    undone_at  TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS entity_relations (
    relation_id    BIGSERIAL PRIMARY KEY,
    subject_id     BIGINT NOT NULL REFERENCES entities(entity_id),
    object_id      BIGINT NOT NULL REFERENCES entities(entity_id),
    relation_type  TEXT NOT NULL,
    source         TEXT NOT NULL CHECK (source IN ('news', 'ksei')),
    state          TEXT NOT NULL DEFAULT 'berjalan' CHECK (state IN ('berjalan', 'rencana', 'berakhir')),
    sitemap_id     BIGINT REFERENCES sitemaps(sitemap_id),   -- news
    evidence       TEXT,                                      -- news
    evidence_norm  TEXT,                                      -- news: casefold, collapsed spaces
    stake_pct      NUMERIC(7,4),                              -- ksei
    as_of          DATE,                                      -- ksei
    holder_kind    TEXT,                                      -- ksei: 'holder' | 'custodian'
    model          TEXT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (subject_id <> object_id)
);

CREATE UNIQUE INDEX IF NOT EXISTS entity_relations_news_uq
    ON entity_relations (subject_id, object_id, relation_type, sitemap_id) WHERE source = 'news';
CREATE UNIQUE INDEX IF NOT EXISTS entity_relations_ksei_uq
    ON entity_relations (subject_id, object_id, as_of) WHERE source = 'ksei';
CREATE INDEX IF NOT EXISTS entity_relations_object_idx ON entity_relations (object_id);

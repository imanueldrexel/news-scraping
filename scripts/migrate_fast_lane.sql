CREATE TABLE IF NOT EXISTS fast_lane_stories (
    story_id BIGSERIAL PRIMARY KEY,
    story_key TEXT NOT NULL UNIQUE,
    canonical_headline TEXT NOT NULL,
    primary_item_id BIGINT,
    sources JSON,
    item_count INTEGER NOT NULL DEFAULT 1,
    first_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_fast_lane_stories_first_seen_at
    ON fast_lane_stories (first_seen_at DESC);

CREATE TABLE IF NOT EXISTS fast_lane_items (
    item_id BIGSERIAL PRIMARY KEY,
    story_id BIGINT REFERENCES fast_lane_stories(story_id),
    source TEXT NOT NULL,
    link TEXT NOT NULL UNIQUE,
    headline TEXT NOT NULL,
    category TEXT,
    published_at TIMESTAMPTZ,
    first_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    is_paywall BOOLEAN NOT NULL DEFAULT FALSE,
    tickers JSON,
    badges JSON
);

CREATE INDEX IF NOT EXISTS idx_fast_lane_items_first_seen_at
    ON fast_lane_items (first_seen_at DESC);

CREATE INDEX IF NOT EXISTS idx_fast_lane_items_source_first_seen
    ON fast_lane_items (source, first_seen_at DESC);

CREATE INDEX IF NOT EXISTS idx_fast_lane_items_story_id
    ON fast_lane_items (story_id);

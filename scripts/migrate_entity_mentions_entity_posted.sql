-- SYS-133 (#310, blocker #510): `entity_mentions` is ~1 GB (~131k heap pages), so
-- `weekly_mentions` (WHERE entity_id = :id AND posted_at >= :since) and `recent_articles`
-- (WHERE entity_id = :id ORDER BY posted_at DESC, sitemap_id DESC LIMIT 300) had to read
-- 5k-22k heap pages on a cold cache (1.1-3.8 s on top-10 entities, failing AC5's < 1000 ms
-- budget). This covering composite index turns both into index-only scans (~5-80 pages).
--
-- Idempotent. Usage (prefer scripts/migrate.py):
--   psql -U postgres -d newsaggregator -f scripts/migrate_entity_mentions_entity_posted.sql

CREATE INDEX IF NOT EXISTS idx_mentions_entity_posted
    ON entity_mentions (entity_id, posted_at, sitemap_id);

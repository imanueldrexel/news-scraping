-- SYS-114 (#291): the publication instant of an article, with its time of day.
-- sitemaps.posted_at stays the int yyyymmdd; this column keeps what news:publication_date
-- says about the hour (before/after the 16:00 WIB close). NULL when the sitemap carries
-- only a date. Additive and nullable: no rewrite, no backfill.
--
-- Usage:
--   psql -U postgres -d newsaggregator -f scripts/migrate_sitemaps_published_at.sql

ALTER TABLE sitemaps ADD COLUMN IF NOT EXISTS published_at TIMESTAMPTZ;

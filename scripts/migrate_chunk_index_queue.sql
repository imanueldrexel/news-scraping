-- SYS-293 (#606, ADR-040 P1-c): outbox queue and triggers for single-writer Qdrant reconciliation.
-- No FK to chunks so deleted-chunk rows outlive the chunk until reconciled.

CREATE TABLE IF NOT EXISTS chunk_index_queue (
    chunk_id BIGINT PRIMARY KEY,
    chunk_level SMALLINT NOT NULL,
    enqueued_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_chunk_index_queue_enqueued_at
    ON chunk_index_queue (enqueued_at);

CREATE OR REPLACE FUNCTION enqueue_chunk_index_row()
RETURNS TRIGGER AS $$
BEGIN
    INSERT INTO chunk_index_queue (chunk_id, chunk_level, enqueued_at)
    VALUES (
        COALESCE(NEW.chunk_id, OLD.chunk_id),
        COALESCE(NEW.chunk_level, OLD.chunk_level),
        clock_timestamp()
    )
    ON CONFLICT (chunk_id) DO UPDATE
        SET chunk_level = EXCLUDED.chunk_level,
            enqueued_at = GREATEST(clock_timestamp(), chunk_index_queue.enqueued_at + interval '1 microsecond');
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_chunks_enqueue_index ON chunks;
CREATE TRIGGER trg_chunks_enqueue_index
    AFTER INSERT OR DELETE ON chunks
    FOR EACH ROW
    EXECUTE FUNCTION enqueue_chunk_index_row();

CREATE OR REPLACE FUNCTION enqueue_sitemap_chunks_on_payload_change()
RETURNS TRIGGER AS $$
BEGIN
    INSERT INTO chunk_index_queue (chunk_id, chunk_level, enqueued_at)
    SELECT c.chunk_id, c.chunk_level, clock_timestamp()
    FROM chunks c
    WHERE c.sitemap_id = NEW.sitemap_id
    ON CONFLICT (chunk_id) DO UPDATE
        SET chunk_level = EXCLUDED.chunk_level,
            enqueued_at = GREATEST(clock_timestamp(), chunk_index_queue.enqueued_at + interval '1 microsecond');
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_articles_topic_enqueue_index ON articles;
CREATE TRIGGER trg_articles_topic_enqueue_index
    AFTER UPDATE OF topic ON articles
    FOR EACH ROW
    WHEN (OLD.topic IS DISTINCT FROM NEW.topic)
    EXECUTE FUNCTION enqueue_sitemap_chunks_on_payload_change();

DROP TRIGGER IF EXISTS trg_sitemaps_payload_enqueue_index ON sitemaps;
CREATE TRIGGER trg_sitemaps_payload_enqueue_index
    AFTER UPDATE OF posted_at, sources ON sitemaps
    FOR EACH ROW
    WHEN (OLD.posted_at IS DISTINCT FROM NEW.posted_at OR OLD.sources IS DISTINCT FROM NEW.sources)
    EXECUTE FUNCTION enqueue_sitemap_chunks_on_payload_change();

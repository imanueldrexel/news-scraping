-- SYS-285 (#594, ADR-040 Phase 0): the RAG keyword search filters chunk_level = 2, but idx_chunks_fts
-- covers L1 and L2 (32% of its rows are L1). A partial GIN index over L2 only; idx_chunks_fts stays
-- for its other readers. Plain CREATE INDEX (migrate.py runs in a transaction): it blocks writes to
-- chunks while it builds, so apply it outside a crawl.

CREATE INDEX IF NOT EXISTS idx_chunks_fts_l2 ON chunks USING gin (fts_vector) WHERE chunk_level = 2;

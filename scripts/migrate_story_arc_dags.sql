-- SYS-340 (#706, ADR-053): Persistent 180-day cross-event Story Arc DAGs & pair judge cache
-- Idempotent PostgreSQL 12.2-compatible migration.

CREATE TABLE IF NOT EXISTS event_centroids (
    event_id               BIGINT PRIMARY KEY REFERENCES events(event_id) ON DELETE CASCADE,
    event_date             DATE NOT NULL,
    vector_fp16            BYTEA NOT NULL,
    idf_entity_ids         BIGINT[] NOT NULL,
    canonical_outlet_count INT NOT NULL,
    updated_at             TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_event_centroids_date
    ON event_centroids (event_date);

CREATE TABLE IF NOT EXISTS story_arcs (
    arc_id            BIGSERIAL PRIMARY KEY,
    root_event_id     BIGINT NOT NULL UNIQUE REFERENCES events(event_id) ON DELETE CASCADE,
    title             TEXT NOT NULL,
    anchor_entity_ids BIGINT[] NOT NULL,
    start_date        DATE NOT NULL,
    last_date         DATE NOT NULL,
    event_count       INT NOT NULL,
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_story_arcs_dates
    ON story_arcs (last_date DESC, start_date DESC);

CREATE INDEX IF NOT EXISTS idx_story_arcs_anchor_entities
    ON story_arcs USING GIN (anchor_entity_ids);

CREATE TABLE IF NOT EXISTS story_arc_edges (
    arc_id          BIGINT NOT NULL REFERENCES story_arcs(arc_id) ON DELETE CASCADE,
    parent_event_id BIGINT NOT NULL REFERENCES events(event_id) ON DELETE CASCADE,
    child_event_id  BIGINT NOT NULL REFERENCES events(event_id) ON DELETE CASCADE,
    cosine_sim      DOUBLE PRECISION NOT NULL,
    idf_jaccard     DOUBLE PRECISION NOT NULL,
    link_method     TEXT NOT NULL CHECK (link_method IN ('deterministic_high', 'judge_verified')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (parent_event_id, child_event_id),
    CHECK (parent_event_id <> child_event_id)
);

CREATE INDEX IF NOT EXISTS idx_story_arc_edges_arc
    ON story_arc_edges (arc_id);

CREATE INDEX IF NOT EXISTS idx_story_arc_edges_child
    ON story_arc_edges (child_event_id);

CREATE TABLE IF NOT EXISTS story_arc_pair_cache (
    parent_event_id BIGINT NOT NULL,
    child_event_id  BIGINT NOT NULL,
    prompt_version  TEXT NOT NULL,
    verdict         TEXT NOT NULL CHECK (verdict IN ('same_arc', 'different', 'unsure')),
    model           TEXT NOT NULL,
    cost_usd        DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (parent_event_id, child_event_id, prompt_version),
    CHECK (parent_event_id <> child_event_id)
);

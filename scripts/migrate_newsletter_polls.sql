-- SYS-312 (#667): aggregate-only daily edition poll vote counts (no PII).
CREATE TABLE IF NOT EXISTS newsletter_poll_votes (
    digest_date DATE NOT NULL,
    option_key  TEXT NOT NULL,
    vote_count  INTEGER NOT NULL DEFAULT 0,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (digest_date, option_key)
);

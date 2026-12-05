-- SYS-284 (#593, ADR-040 Phase 0): nightly L2 lexeme document frequencies for cold DocFrequency lookups.

CREATE TABLE IF NOT EXISTS fts_lexeme_df (
    word TEXT PRIMARY KEY,
    ndoc INT NOT NULL
);

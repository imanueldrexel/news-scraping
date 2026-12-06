
## 2026-12-06: SYS-285 (#594) built and rolled out (ADR-040 Phase 0, FTS)
- **Built:**
  - `e3feb26`: `SET LOCAL jit = off` and FTS submitted to a one-thread pool beside FAISS in `_ranked`;
  - `migrate_chunks_fts_l2_index.sql` (`idx_chunks_fts_l2`);
  - `time_rag_fts.py --warm` and `replay_rag_answers.py --cards-only`;
  - `d01cc13`: `SET LOCAL work_mem = '64MB'` (owner option 1, ADR-040 D6 addendum).
- **Prod:** the migration was applied 12-06 08:36 (71 s). AC4 p95 531 → 367.5/370.6 ms; AC5 cards 16/16 identical.
- **Deviation:** the AC3 test got a seed fixture added after red. The empty test DB plans no GIN index; the red function is unchanged.
- **Tech debt:**
  - the per-hit `sitemaps` join is the next lever, only if prod p95 exceeds 500 ms;
  - the old `idx_chunks_fts` stays for other readers (a later DBT ticket);
  - the web server picks up the change only on restart.

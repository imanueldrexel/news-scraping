
## 2026-12-06: SYS-285 (#594) Phase 0 FTS, prod rollout
- Built `e3feb26`:
  - `SET LOCAL jit = off` in `_fts_search`;
  - FTS submitted to a one-thread pool while FAISS searches (`_ranked`);
  - `idx_chunks_fts_l2` (plain `CREATE INDEX`, 71 s on prod, so outside a crawl).
- Prod: AC5 cards identical 16/16. AC4 p95 509/473 ms against < 450 ms (before 531 ms).
- Cause: lossy bitmaps at the default `work_mem` of 4MB, plus the `sitemaps` join (out of scope).
- **Recommendation (owner to decide):** `SET LOCAL work_mem = '64MB'` on the FTS statement only. It measured p95 398 ms. It is statement-scoped, so it doesn't add to the host's memory pressure outside a search.
- Not recommended now: raising `shared_buffers` (128MB default). It is server-wide and competes with the host's memory limit (ADR-040).
- Gotchas:
  - an empty test DB plans no GIN index;
  - judge GIN plans only on committed, `VACUUM`ed rows (EXPERIMENTS 2026-12-06);
  - the AC5 before run needs `VECTOR_DB_NAME_L1/L2` pointed at the repo's indexes when run from a scratch archive;
  - load FAISS in a second process only with ≥ 10 GB available.

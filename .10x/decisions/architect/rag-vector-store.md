# rag-vector-store — architect review of ADR-040 (draft 4)

## 2026-12-05: review of ADR-040 draft 4 (Qdrant derived index + ONNX MiniLM)

**Verdict: approve the direction, with changes before the owner signs.** Postgres stays the only source of truth, and the vectors become a derived index behind one port, with an outbox for sync. That is the right shape. The changes below are gaps in coverage, in failure handling and in how the gates are defined. None of them argues for another store.

### Checked against the code (2026-12-05)
- `web/app.py:165` `_refresh_faiss_if_stale` runs inside the request that trips it, which stalls that request. Other requests take a non-blocking lock and keep searching. The ADR is right.
- `chunk_faiss_data_source.py:208` `_reload` builds the new index while `self.vs_l2` still points at the old one. **Today's reload therefore already peaks at two copies.** The ADR rejects a background reload because two copies would OOM, but the code it keeps until Phase 2 already does that.
- The live web process (uvicorn, pid 8072) has **16.64 GB private commit and a 0.02 GB working set**, so it is almost entirely paged out. Free RAM is 12.93 of 31.37 GB, and no crawl was running. That is more than the ADR's 9–11 GB "one copy". The EXPERIMENTS log also shows the host's low-memory reaper killing runs that overlapped the 07:00 crawl (2026-11-10, SYS-198 training).
- `search_l2` catches every exception and returns `[]`. A dense outage today is silent.

### Findings (ranked)
1. **The consumer inventory is incomplete (blocks approval).** The ADR names 4 consumers. The code has 18 modules and about 44 scripts that touch FAISS:
   - modules: `story_arc`, `newsletter_edition` (centroid from the plan's vectors), `l1_search`, `store_repair`, `source_worker`, `run_lock`, `newsletter_app`;
   - scripts: `repair_faiss_posted_at`, `check_store_consistency`/`repair_store_consistency`, `rechunk_stale_chunks`, `dedupe_chunks`, `backfill_orphan_chunks`, `recrawl_faiss_orphans`, `reset_faiss_index`, `cleanup_offtopic_articles`, `settle_out_of_scope_links`, `requeue_cascaded_articles`, `drop_oversized_queued_chunks`, `dedupe_sitemap_links`, `backfill_missing_articles`, `repair_boilerplate_bodies`, `backfill_pending_embeddings`, plus the experiment scripts.

   Add a table: consumer → port method, or retire. The port probably also needs:
   - a date-window L1 search (`thread_finder`'s `ARC_LOOKBACK_DAYS`);
   - fetching L1 vectors by `sitemap_id` (newsletter centroids);
   - enumeration for the consistency check.
2. **DBT-43's run-lock test goes blind after cutover.** It finds writers by the FAISS symbols they use (`ChunkFAISSDatasource`, `load_index`, ...). Once those are retired, a Qdrant writer escapes the test. The test must find writers by the port's write methods, in the same change that adds the port.
3. **Make the outbox the only sync path, with reconcile semantics.** A queue row should mean "make Qdrant match Postgres for chunk X":
   - the chunk exists and is live: upsert, or only `set_payload` when the point exists;
   - otherwise: delete the point.

   Payload writers then enqueue instead of calling `set_payload` directly. That removes a race: a writer commits, calls `set_payload`, and the sweeper then upserts a payload it read before that commit. It also removes the delete-ordering rule. A queue row has no FK, so it outlives the deleted chunk. The synchronous delete in SYS-54 can stay as a fast path.
4. **The failure modes are not stated.** Qdrant down:
   - the crawl continues, and its rows stay queued;
   - the web serves FTS-only;
   - `/api/health` and the daily Telegram line report it.

   Write this down, because this repo's history is silent failures (`search_l2` returns `[]`). Also state the queue's age alarm: an oldest `enqueued_at` above N hours means the sweeper is stuck.
5. **The memory context is understated, so the timing is wrong.** Replace "OOM at ~10M chunks (~10 months)" with measured numbers: commit and peak for web + crawler + Postgres during the 07:00 crawl. The runway is months at most. There is also a stall cause the ADR does not list: a paged-out web process pages in 3.5 GB of vectors on its first brute-force scan. Measure a first query after a crawl before blaming the unpickle alone.
6. **Two gates cannot pass, or would fail for reasons outside this ADR.**
   - "0 requests > 5 s during a crawl's save" also counts cold Postgres FTS (1.8–4.1 s), which the ADR says it does not change. Gate the **dense path** during a save (`< 200 ms` p99), not the whole request.
   - "whole `retrieve()` warm p95 < 500 ms" includes the follow-up rewrite model call (`query_processor.py:352`). Define the query set: standalone questions, rewriter off, as the parity gate already does.
   - Gate whole-search after **Phase 2 alone**, and keep Phase 3 as the lever if it misses.
7. **Phase 3 must cover every MiniLM caller,** not "crawler, newsletter and web": `newsletter_app.py:105` (`HuggingFaceEmbeddings`), `newsletter_generator.py:586` (`SentenceTransformer`), and every script that embeds. Extend SYS-61's encoder record check to `runtime` and `precision`, so a PyTorch writer refuses to write into an ONNX collection. EVENT_VEC and the probe are e5 and unaffected.
8. **Snapshots must leave WSL2.** The named volume and its snapshots live in the same WSL distro. Copy each snapshot to `backup_db.py`'s destination, or losing the distro loses both the index and its backup.
9. **Name the missing alternative:** one FAISS `IndexIDMap2(IVF1024_SQ8)` keyed by `chunk_id`, no pickle, mmap-loaded.
   - It supports `remove_ids` and `IDSelector` filters. It removes the 42 s unpickle and most of the RAM. Recall is 0.982 at nprobe 64, measured.
   - It is still rejected: it remains files shared by the crawler, the web and about 40 scripts, so the run lock, generation and journal machinery (the scar-tissue list) stays. Only a server removes that.
   - Recording this makes the Qdrant choice harder to re-argue.

### What is right and should not change
- Postgres is the truth, Qdrant is derived, `point_id = chunk_id`, and parity on top-5 cards at each cutover.
- The outbox is empty in steady state, and its row is inserted in the chunk's transaction.
- Lexical search stays in Postgres with the Phase 0 fixes, and sparse search is deferred with a trigger.
- PG 17 is decoupled, and the pgvectorscale rejection is right (`/entitas` `shared_buffers`).
- The one-way door is the retirement of `NEWS_L1/L2`, and it sits behind the restore drill.

## 2026-12-05 (later): owner approved; ADR-040 draft 5 written
- **Owner approved:** the nine changes, Phase 0 now, the memory trigger for Phases 1-2, and the ONNX split. ADR-040 status: accepted (draft 5); the owner reads the text before the Phase 0 tickets are filed.
- **The design moves that matter:**
  - **One writer.** The reconciler is the only code that calls `upsert`/`delete`/`set_payload`, and only the `.scheduled_crawl.lock` holder runs it. Everything else enqueues (`chunk_index_queue`: `chunk_id`, `chunk_level`, `enqueued_at`; no FK; `ON CONFLICT DO UPDATE enqueued_at`). The queue row is deleted only when its `enqueued_at` is unchanged.
  - **The port takes vectors, not text:** `search(level, vector, k, filters)`, `vectors`, `lead_vectors`, the writes (reconciler only), `scroll`/`count`, `health()`.
  - **A read-only FAISS adapter of the same port,** for the Phase 2 shadow. FAISS keeps being written until the cutover, so a rollback is a flag.
  - **Failure table:** Qdrant down means FTS-only and is visible on health; queue age above 26 h alarms; an encoder mismatch refuses.
- **Ticket outline for PM** (bounded; each <= 5 ACs):
  - P0-a: `jit = off` + `fts_lexeme_df` + the partial GIN index + parallel dense/FTS (Phase 0 gates).
  - P0-b: the page-in measurement (recorded, not gated). It can fold into SYS-41.
  - SYS-41 #127 amendment: peak commit of web + crawler during the 07:00 crawl, on the health line (the trigger).
  - After the trigger: P1-a container + copied-out snapshots + restore drill; P1-b port + both adapters + the writer test; P1-c queue migration + reconciler + `reconcile_index.py` + the crawl wiring; P1-d backfill with three counts.
  - Then P2-a shadow parity + recall gates; P2-b read cutover + consumer inventory; P2-c FAISS retirement after the outage and restore drills.

## Amendment 2026-12-06: SYS-285 AC4 missed. Recommend per-statement `work_mem`; keep the gate
- **Facts (EXPERIMENTS 2026-12-06):**
  - FTS warm p95 was 531 ms before and is 509/473 ms after Phase 0, against the `< 450 ms` gate; the 4MB baseline swings 430–509 ms run to run.
  - The cost is lossy bitmap rechecks at `work_mem` 4MB, plus the per-hit `sitemaps` join.
  - `SET LOCAL work_mem` per statement: 16MB gives 422 ms, 64MB gives 398 ms. Cards are identical 16/16 (AC5).
- **Options weighed:**
  1. `SET LOCAL work_mem = '64MB'` on the FTS statement. Recommended.
  2. Amend AC4. Rejected: it moves a pre-registered gate after seeing the result (ADR-035), and the CTO's rule is to fix the cause, not the gate.
  3. The `sitemaps` join. Kept as ADR-040 D6's named next lever if prod p95 exceeds 500 ms after (1). It changes the SQL's shape (filters and recency use `posted_at`), so it needs its own parity check; it is not a Phase 0 one-liner.
- **Why (1):**
  - It is the same pattern as `jit = off`: scoped to one statement, reversible by deleting one line, and with no server restart.
  - Memory is bounded by the plan, not the corpus: at most about 64MB × (bitmap + hash) × 3 processes ≈ 384MB, only while a search runs. In practice an exact bitmap for ~190k rows needs about 10–20MB.
  - This keeps it inside the host's memory budget, the binding constraint. A server-wide `work_mem` or `shared_buffers` raise would not.
- **Conditions:**
  - AC4 text unchanged;
  - dev reports two consecutive `--warm` runs, because a single run sits within noise of the bar;
  - ADR-040 D6 gets a one-line addendum when the owner agrees;
  - the `test_rag_keywords` fake skips any `SET LOCAL`, not only `jit`.
- **Not now:** `shared_buffers` (128MB default). It is server-wide, needs a restart, and competes with the web + crawl memory that ADR-040 is about. Revisit after Phase 2 frees 10–16GB.

## Amendment 2026-12-07: is the crawl worker's 22.46 GB "expected from parallelism"? (owner hypothesis)
- **Owner's hypothesis:** the crawler is parallel, so it should be expected to use most of the memory.
- **Facts (code + 12-06 07:00 log, `logs/scheduled_crawl_2026-12-06_0700.log`):**
  - One worker *process* (`SourceWorker`, spawn) ran all 54 jobs (pid 47432). Sources run one at a time.
  - The parallelism is threads inside that process: `ThreadPoolExecutor(max_workers=MAX_WORKER)` in `crawler.py:291/701`. `MAX_WORKER` is unset in `.env`, so it is Python's default of `min(32, 16+4) = 20` threads.
  - Threads share one heap: there is **one** copy of NEWS_L1/L2, e5-large and MiniLM, not 20.
  - 0 stale-index reloads (no SYS-53 double copy), 0 respawns or timeouts, 48 deferred-flush saves. `save_local` streams to disk, and `check_fresh`/`disk_generation` only `stat` the files.
- **Budget estimate:**
  - resident all run: NEWS_L2 ~7.6 + NEWS_L1 ~1.5 + e5-large 2.2 + MiniLM/torch ~1 + key cache (2.6M tuples to UUIDs) ~0.8, about **13 GB**;
  - per-thread working set: 20 × one page (HTML + bs4 tree + trafilatura/newspaper3k), about **0.1–1 GB**, transient;
  - so roughly **9 GB of the 22.46 GB peak is unexplained**.
- **Verdict on the hypothesis:** parallelism cannot account for it as "20 copies". It could account for a ratchet: concurrent page trees fragment pymalloc arenas, and the high-water mark never returns. That is the one form of the hypothesis still open.
- **Experiment (running, $0, read-only):** `scripts/experiments/sample_crawl_memory_timeseries.py` samples the worker's private commit, working set and threads every 10 s through the 12-07 07:00 crawl into `reports/crawl_memory_timeseries_2026-12-07.csv`, to be lined up against the crawl log.
  - Plateau right after init, then saw-tooth per fetch batch back to it: **transient (parallelism)**. Lever: `MAX_WORKER`.
  - Steps up source after source and never returns: **ratchet (fragmentation or accumulation)**. Lever: recycle the worker every N sources (`SourceWorker` already respawns cleanly).
  - A plateau at ~22 GB from init onwards: the static estimate is wrong (e.g. the docstore is larger than its pickle suggests). Phase 2 removes it.
- **12-07 run: no data.** The sampler matched a shell that named the script instead of the crawl, and saw no worker; fixed (python argv match, every candidate checked). OPS-65 row 9620: total 34.35 / crawl 20.67 / web 13.69 GB, so the trigger held a second time. Re-run on 12-08 07:00 from a terminal outside Claude Code. See EXPERIMENTS 2026-12-07.
- **Does it change ADR-040?** No. After Phase 2: web 13.8 → ≤ 3 GB, and the crawler loses ~9 GB of FAISS. That leaves ~16.5 GB against the 25.1 GB trigger, whatever the cause of the rest. The result only picks the cheap interim lever, and whether P2 needs a crawler peak gate beyond OPS-65's line.

## 2026-12-08: review of the SYS-293 prod rollout (outbox table + triggers)
- **Locking:** `CREATE TRIGGER` takes SHARE ROW EXCLUSIVE on chunks/articles/sitemaps. That conflicts with writers only, and there were 0 sessions on the DB. `migrate.py` commits the file and its `schema_migrations` row as one transaction, so a failure leaves nothing half-applied.
- **Trigger semantics checked against the crawl:** chunk INSERT/DELETE enqueue per row; `articles` fires only on `UPDATE OF topic` with a changed value, and the crawl's article insert is `DO NOTHING`; `sitemaps` fires only on a changed `posted_at`/`sources`, and the crawl skips links it already has. The crawl therefore enqueues only its own chunks, and AC5's "queue = 0" is reachable. The DBT-23 upsert path (an UPDATE, so no trigger) is covered by the explicit `enqueue_chunks` in `save_chunks`.
- **Hazard, filed as SYS-298 (#612, P2):** the crawl's post-SYS-54 `reconcile_index(drain=True)` drains the whole queue inline. A bulk topic or `sources` change, or a re-chunk, would make the next crawl embed up to 2.65M chunks under the run lock. It is latent tonight (nothing bulk-updates). Until SYS-298 lands, run `scripts/reconcile_index.py` by hand after any such script, outside crawl hours.
- **Rollback:** drop the 3 triggers, 2 functions and the table, and delete the `schema_migrations` row (SQL in `tickets/SYS-293.md`).
- **Verify after 07:00:** queue count/age; `crawl_log.error_msg` notes; Qdrant `/collections` point counts against the chunks saved by the run; crawl duration and the `crawl_memory` sampler (pending from 12-07).

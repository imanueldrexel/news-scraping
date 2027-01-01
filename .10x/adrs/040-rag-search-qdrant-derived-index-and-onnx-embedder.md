# ADR-040: RAG dense search moves from flat FAISS files to Qdrant as a derived index

**Status:** accepted (owner, 2026-12-05), draft 5. This draft carries the review changes the owner approved: the nine architect changes, Phase 0 now, Phases 1–2 started by a memory trigger, and the ONNX encoder split into its own decision. The owner reads this text before the Phase 0 tickets are filed.
**Deciders:** owner, CTO, architect.
**Related:** SYS-41 (#127), ADR-005, ADR-006, ADR-007, ADR-008, ADR-012, ADR-013, ADR-016, ADR-035. Reviews: `.10x/decisions/architect/rag-vector-store.md`, `.10x/decisions/cto/rag-vector-store.md`.
*(The file name still says "onnx-embedder" so links keep working; the encoder is out of scope since draft 5, see "Split out".)*

## Context

### Measurements
- **Corpus, measured 2026-12-05:**
  - host: `16` CPU cores, `33.7 GB` RAM installed (`31.37 GB` visible to Windows), `FAISS 1.11.0 AVX2`, `torch 2.8.0+cpu`, `onnxruntime 1.19.2`, `PostgreSQL 12.2`;
  - `320,069` articles, `320,069` L1 chunks, `2,297,502` L2 chunks.
- **Disk:** the flat FAISS + LangChain pickle files take `~12.0 GB` in all:
  - `NEWS_L2`: `3.53 GB` `index.faiss` + `1.53 GB` `index.pkl`;
  - `NEWS_L1`: `492 MB` `index.faiss` + `467 MB` `index.pkl`;
  - plus the `.bak` copies.
  - Growth is `725k–880k` L2 chunks/month: `~1.6 GB/month` live, `~3.2 GB/month` with `.bak`.
- **Memory today, the binding constraint (measured 2026-12-05, no crawl running):**
  - The web process (uvicorn) holds `16.64 GB` of private commit with a `0.02 GB` working set: it is almost entirely paged out. Free RAM is `12.93 / 31.37 GB`.
  - A crawl adds its own copy of `NEWS_L2` (`~7.6 GB` in memory, `newsletter_app.py`) and the e5-large probe (`2.2 GB`).
  - The host's low-memory reaper has already killed runs that overlapped the 07:00 crawl (EXPERIMENTS 2026-11-10, SYS-198 training).
  - **Every reload already holds two copies:** `ChunkFAISSDatasource._reload` loads the new index while `self.vs_l2` still references the old one.
  - The runway is months at most, not the `~10M`-chunk cliff (`~10` months) that draft 4 assumed.
- **Measured RAG latencies on the live corpus, per stage:**
  - **Cold start or synchronous reload** (`_refresh_faiss_if_stale` inside `_retrieve`): about `75–85 s` in total.
    - `42.3 s` L2 unpickle and `7.0 s` L1 unpickle;
    - `22.3 s` PyTorch/MiniLM load, plus the FAISS read.
    - The request that triggers it stalls; the others keep searching the old copy.
  - **Page-in after a crawl (not yet measured):** a paged-out web process pages in the `3.5 GB` of vectors on its first brute-force scan. It may explain the first slow query after a crawl, alongside the reload.
  - **Brute-force `IndexFlatL2` search:** `378 ms/call` at `2.3M` vectors.
    - It is 100% RAM-bandwidth bound: `349 ms` on 1 thread, `378 ms` on 16.
    - A question makes 2–4 calls (abbreviation expansion, the `"pekan ini"` soft window): `378–1,512 ms`.
  - **Cold `DocFrequency._count`:** `715–5,766 ms` on the first unseen word (`0.2 ms` warm), from `LIMIT 229,750` heap fetches for words outside `pg_stats`.
  - **Postgres `_fts_search`:** `1,848–4,124 ms` cold, `254–576 ms` warm.
    - `145 ms` of it is PG 12 JIT overhead.
    - The non-partial `idx_chunks_fts` GIN index covers L1 and L2, so the search reads 32% L1 rows.
    - Up to `6,750` random PK joins to `sitemaps` are made just for `posted_at`.
  - **CPU MiniLM embedding:** `57–400 ms` per query, plus `~200–350 ms` in `_about_first` (live re-embedding of up to 20 candidate titles).
- **Operational scar tissue:** `DBT-10`, `OPS-04`, `OPS-26/31`, `DBT-43`, `SYS-53/56/60/64`, `DBT-16`, `SYS-91/92`, `SYS-141` and `DBT-74` all come from two things: flat FAISS + pickle files shared as a concurrent database by the crawler, the web and about 40 scripts, and drift between the two stores.
  - `/entitas` already sits near its cold-buffer ceiling (`908 ms` DB-cold against a `1,000 ms` bar, `SYS-262`), so heavy vector I/O must not compete with Postgres `shared_buffers`.
- **FAISS ANN benchmark** on `200,000` real `NEWS_L2` vectors (50 real queries):

  | index | median | p95 | R@10 | R@100 |
  |---|---|---|---|---|
  | `FlatL2` (exact) | `27.86 ms` | `36.23 ms` | `1.000` | `1.000` |
  | `HNSWFlat` (M=32, ef=128) | `0.77 ms` | `1.17 ms` | `0.996` | `0.964` |
  | `HNSWSQ8` (M=32, ef=128), ~4× less vector RAM | `0.92 ms` | `1.74 ms` | `0.988` | `0.961` |
  | `IVF1024_SQ8` (nprobe=64) | `1.79 ms` | `2.59 ms` | `0.982` | `0.945` |
  | `IVF1024_PQ48x8` (nprobe=64), **ruled out**: recall collapses | `1.49 ms` | `2.19 ms` | `0.698` | `0.652` |

### What the code does today (read 2026-12-05)
- **Vectors are unit-normalised** (`normalize_embeddings=True`), so ranking by cosine is identical to ranking by `IndexFlatL2`. `semantic_score` is the cosine, `1 - d/2` (SYS-110).
- **FAISS keys are LangChain UUIDs, not chunk IDs.** `_to_document` stores no `chunk_id`. The only link is `chunks.embedding_id`, and some chunk rows have it `NULL` (`scripts/backfill_pending_embeddings.py`).
- **`chunks.chunk_status` already has two states:** `pending_embedding` → `embedded`.
- **The "pekan ini" second pass is a ranking rule, not a FAISS workaround.** `candidates()` ranks inside the window first. When fewer than `RAG_TOP_K` window articles may lead, it runs an unwindowed pass to fill the rest (ADR-013).
- **SYS-208 `opening_similarity` uses two signals:** the stored NEWS_L1 lead vector, looked up by ID, and the headline, embedded live. Headline vectors are stored nowhere.
- **A dense outage is silent:** `search_l2` catches every exception and returns `[]`.
- **18 modules and about 44 scripts touch FAISS**; see "Consumer inventory".

### What users feel
- On Tanya Berita the cards render first; the answer then takes `~1.5–3.5 s`. Retrieval under `~300–500 ms` already feels immediate.
- What hurts:
  - the `1.5–6.0 s` slow queries;
  - the `5.8 s` cold-word spikes;
  - the `50–80 s` reload stalls;
  - a host near its memory limit, where the reaper kills scheduled work.
- **There is no user-facing need for whole search under 80 ms.**

## Decision

1. **Postgres stays the sole source of truth; Qdrant is a derived index.**
   - One `qdrant/qdrant` container in `docker/docker-compose.yaml` (the live compose file, not the abandoned root one), with the named volume `newsaggregator_qdrant`.
     - The volume must stay a Docker named volume on WSL2 ext4, never a Windows host bind mount, so that `on_disk` rescoring reads do not cross the Windows/WSL2 filesystem bridge.
   - Postgres keeps every canonical row, and the daily `pg_dump` stays vector-free.
   - **After Phase 2, Qdrant holds the only copy of the vectors.** So:
     - a daily Qdrant snapshot is **copied out of WSL2** to the same destination as `backup_db.py`'s dumps, and the last 7 are kept there; a snapshot left inside the volume's distro dies with it;
     - the fallback is a full re-embed from Postgres text; Phase 1 measures how long it takes and OPERATIONS.md records it;
     - a rebuild uses the current encoder (the `{model, revision, runtime, precision}` in the collection metadata), so it reproduces the vectors, not merely approximates them.

2. **Sync: one outbox queue, and one writer, the reconciler.**
   - **No `chunk_status` flips.** `chunks` already carries `idx_chunks_status` (`161 MB` btree), so an update to `chunk_status` can never be a HOT update. Every flip writes a new heap tuple plus entries in all 7 indexes, including the `739 MB` `idx_chunks_fts` GIN index.
   - **The queue:** `chunk_index_queue(chunk_id BIGINT PRIMARY KEY, chunk_level SMALLINT NOT NULL, enqueued_at TIMESTAMPTZ NOT NULL DEFAULT now())`.
     - It has no FK to `chunks`, so a row outlives the chunk it names.
     - It is empty in steady state: no ledger of every chunk, and no 10M-row anti-join.
   - **A queue row means "make Qdrant match Postgres for this chunk".** Every change that Qdrant must reflect enqueues, **in the same transaction** as the change, with `ON CONFLICT (chunk_id) DO UPDATE SET enqueued_at = now()`. The changes are:
     - a new chunk row;
     - a deleted chunk row, including SYS-54's terminal-sitemap block and every repair script;
     - a change to `articles.topic`, `sitemaps.posted_at` or the source of a sitemap: all of its chunk ids are enqueued.
   - **The reconciler** (`reconcile(chunk_ids)`) is the only code that writes to Qdrant. For each queued row it reads Postgres at that moment:
     - the chunk exists and its sitemap is not terminal, and the point exists: `set_payload` from Postgres;
     - the chunk exists and is live, but there is no point: embed and upsert, with `point_id = chunk_id`;
     - otherwise: delete the point from the collection of `chunk_level`.
     - Then it deletes the queue row `WHERE chunk_id = ? AND enqueued_at = ?`, the value it read. A row enqueued again meanwhile stays queued.
   - **Only the holder of `.scheduled_crawl.lock` (OPS-26) runs the reconciler.** That means one reconciler at a time, so it cannot resurrect a point by interleaving with another reconciler.
     - The crawl reconciles the chunk ids it just wrote, after each batch commits.
     - `scripts/reconcile_index.py` (the sweeper) drains the queue: at the end of each scheduled crawl, in the 21:00 nightly, and by hand. Without the lock it refuses with exit 2.
     - Every other writer (scripts, SYS-54, payload changes) only enqueues. Its change reaches Qdrant at the next reconcile.
   - **Readers do not wait for the sweep.** A dense hit whose chunk row is gone is dropped when the hits are joined to Postgres for the cards (ADR-005). A payload filter can miss a re-dated article until the next reconcile, at most one crawl or nightly later, and the consistency check reports it.
   - **The duplicate check moves to Postgres.**
     - Today `save_chunk_data` uses the FAISS docstore to spot already-embedded chunks: they get no new row, but their `sitemap_id`s are still returned.
     - After the cutover that check is the `ON CONFLICT` on DBT-09's unique key `(sitemap_id, chunk_level, chunk_index)`.
     - `test_save_chunk_data.py` and `test_mark_attempted_wiring.py` pass unchanged.
   - **Old columns:**
     - After the cutover, vector lookups go by `chunk_id`, not `embedding_id`.
     - New rows are written with `embedding_id = NULL` and `chunk_status = 'embedded'`.
     - The readers that treat `embedding_id IS NULL` as "not embedded" switch to the queue in the same change: `SQLAlchemyChunkDataSource.load_unembedded_chunks`/`set_embedding_ids`, `scripts/run_scheduled_crawl.py` and `scripts/backfill_pending_embeddings.py`.
     - Dropping the two columns is a later DBT ticket.
   - **The run-lock test follows the writer.** DBT-43's test finds writers by the FAISS symbols they use, so it goes blind once those are retired. In the change that adds the port, it is replaced by a test that fails when any module other than the reconciler calls a write method of the port (`upsert`, `delete`, `set_payload`).

3. **One domain port, `ChunkSearchRepository`** (`newscrawler/domain/repositories/`). It takes vectors, not text: encoding stays in the encoder, which is the PyTorch MiniLM today. Methods:

   | method | for |
   |---|---|
   | `search(level, vector, k, filters)`, where filters are a `posted_at` range, sources and topics, returning `[(chunk_id, sitemap_id, posted_at, score)]` | RAG L2, both the windowed pass and the fill-up pass; `thread_finder`'s L1 window (`ARC_LOOKBACK_DAYS`) |
   | `vectors(level, chunk_ids)` | `similarity()` (SYS-106) |
   | `lead_vectors(sitemap_ids)` | `opening_similarity()` (SYS-208); newsletter story centroids |
   | `upsert`, `delete`, `set_payload` (by `chunk_id`) | the reconciler only |
   | `scroll(level, page)`, `count(level)` | the consistency check |
   | `health()` returns `ok`, `unavailable` or `encoder_mismatch` | `/api/health`, the daily Telegram line |

   - `score` is on today's cosine scale, so floors and weights (ADR-007) do not change.
   - No Qdrant or FAISS type leaks out of the adapter.
   - Phase 1 also writes a FAISS adapter of the same port, read-only, for the shadow comparison. It is retired with the files.

4. **Collections and settings.**
   - `news_l2` and `news_l1`: `384-d`, Cosine, HNSW `M=32`, SQ8 quantization kept in RAM, original vectors `on_disk`, **rescoring on**. Quantized scores are approximate, and `passes_floor` thresholds `semantic_score`.
   - Payload `{sitemap_id, posted_at (int yyyymmdd), topic, source}`, each with a payload index.
     - The headline, portal and date on the cards still come from Postgres (ADR-005); they are not copied into Qdrant.
   - The collection metadata records `{model, revision, runtime, precision}`, today `{paraphrase-multilingual-MiniLM-L12-v2, <rev>, pytorch, fp32}` (SYS-61). The reconciler refuses to write a vector from a different encoder, and `health()` reports `encoder_mismatch`.
   - **RAM:**
     - `~1.5 GB` today;
     - `~6 GB` at `10M` chunks with the HNSW graph in RAM, less with the graph on disk;
     - the WSL2 memory cap (`.wslconfig`) must leave room for it.
   - **Retires:**
     - `NEWS_L1/`, `NEWS_L2/`, `index.pkl`, `index_generation.py`;
     - the synchronous `refresh_stale()` and `_refresh_faiss_if_stale`;
     - the FAISS write path's lock, generation and journal checks;
     - SYS-58's unsaved-discard replay;
     - `RAG_FILTERED_K` over-fetching, because the filters run inside Qdrant.
   - **Kept unchanged:**
     - the ADR-013 fill-up pass, now a second filtered `search` call;
     - SYS-208's two signals: lead vectors come from `lead_vectors()`, and headlines are still embedded live.

5. **Failure modes are stated and visible, never silent.**

   | failure | crawl | web | detected by |
   |---|---|---|---|
   | Qdrant down or unreachable | saves articles and chunks; the reconcile fails, rows stay queued, and the run is `completed` with a note | the dense half is skipped and cards come from FTS only; `retrieve()` logs `dense=unavailable` | `health()` on `/api/health` and the daily Telegram line |
   | Queue stuck (sweeper not running, or failing) | unaffected | new articles are missing from dense search | oldest `enqueued_at` above `26 h` (two crawls missed) alarms on the Telegram line |
   | Payload drift | — | a filter can miss a re-dated article | the nightly consistency check, baseline 0 after a reconcile |
   | Encoder mismatch | the reconciler refuses; rows stay queued | search continues on the stored vectors | `health()` reports `encoder_mismatch` |
   | Volume lost | — | FTS only until restored | restore from the copied-out snapshot (drill below); the fallback is a full re-embed |

6. **Lexical search stays in Postgres (ADR-006 unchanged). Phase 0 changes:**
   - `SET LOCAL jit = off`;
   - a nightly `fts_lexeme_df` table built from `ts_stat`. Cold `DocFrequency` misses drop from `5,766 ms` to an expected `< 0.5 ms`; the gate is `< 5 ms`;
   - a partial GIN index `WHERE chunk_level = 2`;
   - dense and FTS retrieval in parallel threads;
   - *(addendum 2026-12-06, owner-approved)* `SET LOCAL work_mem = '64MB'` on the FTS statement: at the 4MB default, common-word bitmaps went lossy and warm p95 stayed at `473–509 ms`; with it, `398 ms` (EXPERIMENTS 2026-12-06).
   - *(addendum 2026-12-13, SYS-307 #644)* `_fts_sql`'s `WHERE` asks the GIN index for the keyword rule itself (`_precise_tsquery`): an OR of the `need`-subsets of anchors ANDed, then ANDed with the OR of the names, as per-word bind parameters; `:anchors` remains where the rule needs it (need 1, one anchor, past 20 operands) and in `ts_rank_cd`. On prod, warm FTS p95 `556.8 ms` (a0a8c30) -> `117.8` / `114.1 ms` on two consecutive runs with `ids identical 50/50`, and warm `retrieve()` p95 `390` / `405 ms` with `cards identical 72/72` (EXPERIMENTS 2026-12-13). The trap below is not lifted in general: this ANDs only what the rule already requires.
   - *Measured PG 12 trap:* do **not** push `AND` combinations into `to_tsquery` globally. PG 12 underestimated `rupiah & melemah` (`423` rows estimated against `10,810` actual) and disabled parallel workers (`437 ms` → `813 ms`).
   - **Qdrant sparse vectors are deferred to a future ADR.** Trigger: FTS warm p95 above `500 ms` on prod.
     - ADR-006's rules (a name is required; IDF-weighted *coverage*) are not a plain sparse dot product, so parity there is a project of its own.
     - If the trigger fires, the next cheaper lever is the per-hit join to `sitemaps` for `posted_at`.

7. **The Postgres 12.2 → 17 upgrade is decoupled from RAG.** It is its own ticket, with no vector or BM25 extensions.

## Consumer inventory (disposition at the Phase 2 cutover)

**Modules**

| consumer | today | after Phase 2 |
|---|---|---|
| `web/query_processor.py` | `search_l2`, `similarity`, `opening_similarity` | `search(l2, filters)`, `vectors`, `lead_vectors` |
| `web/app.py` | `_refresh_faiss_if_stale`, the `_faiss_ds` singleton | reload retired; port client singleton |
| `core/thread_finder.py`, `core/story_arc.py`, `core/newsletter_edition.py`, `core/newsletter_generator.py` | `search_l1(vector, k)` callable | same callable over `search(l1, posted_at window)` |
| `infrastructure/.../faiss/l1_search.py` | wraps a loaded LangChain store | re-implemented over the port |
| `application/newsletter_app.py` | `load_index(NEWS_L1)` read-only | port client; no index load |
| `infrastructure/repositories/.../data_flow_repository_impl.py`, `application/api/crawler_api.py`, `.../lambda_handler.py` | build `ChunkFAISSDatasource`; SYS-58 discard replay | build the port and the reconciler; discard replay retired |
| `infrastructure/.../faiss/chunk_faiss_data_source.py`, `index_generation.py` | the store itself | Qdrant adapter + read-only FAISS shadow adapter (Phase 1-2); FAISS files retired |
| `tools/store_repair.py` | deletes vectors, atomic save | enqueue + reconcile |
| `tools/source_worker.py` | holds the indexes for the run | writes chunks + queue rows; reconciles under the lock |
| `tools/run_lock.py` | `refuse_foreign_writer` on FAISS save | the lock stays (crawl, reconciler); the FAISS refusal retires |
| `core/entity_central.py`, `core/constants.py` | comments, `VECTOR_DB_NAME_*` | names updated; constants retired |

**Scripts**

| script | after Phase 2 |
|---|---|
| `check_store_consistency.py` | rewritten: Postgres against Qdrant (`count`, `scroll`, payload compare), plus queue age |
| `repair_store_consistency.py` | enqueue the mismatches, then `reconcile_index.py` |
| `rechunk_stale_chunks.py`, `backfill_orphan_chunks.py`, `drop_oversized_queued_chunks.py`, `dedupe_chunks.py` | chunk writes + enqueue in one transaction; no vector code |
| `cleanup_offtopic_articles.py`, `settle_out_of_scope_links.py`, `requeue_cascaded_articles.py`, `repair_boilerplate_bodies.py`, `backfill_missing_articles.py`, `dedupe_sitemap_links.py` | Postgres changes + enqueue; no vector code |
| `run_scheduled_newsletter.py` | through `newsletter_app` (port) |
| `backfill_pending_embeddings.py`, `repair_faiss_posted_at.py`, `recrawl_faiss_orphans.py`, `reset_faiss_index.py` | **retired**: the queue and the reconciler do their job |
| `scripts/experiments/*` (about 27) | not migrated: historical. A later experiment that needs vectors uses the port |

## Phased rollout
- **Phase 0 (now; quick wins, no relevance change):**
  - Decision 6 as one or two P2 tickets;
  - the page-in measurement: the first `retrieve()` after the 07:00 crawl, against the same query warm.
  - Do **not** add a background dual-copy reload stopgap: today's reload already peaks at two copies, and making that peak routine on this host risks the OOM it causes.
  - **The `50–80 s` reload stalls stay until Phase 2.**
- **Trigger for Phases 1–2: memory, not chunk count.** Start when either holds:
  - the peak private commit of web + crawler, sampled every 30 s during the 07:00 crawl, exceeds `80%` of visible RAM (`25.1 GB` of `31.37 GB`);
  - a scheduled run is reaped once more.

  SYS-41 (#127) records that measurement and puts it on the health line. Today's idle numbers (web `16.64 GB` alone) suggest the trigger is already met. If SYS-41 confirms it, Phase 1 follows the ticker method search directly.
- **Phase 1 (Qdrant, port, backfill, sync):**
  - Bring up the container and the snapshot job, with snapshots copied out of WSL2.
  - Write the port, the Qdrant adapter, the read-only FAISS adapter, `chunk_index_queue` (a migration) and the reconciler.
  - Backfill:
    - copy the existing vectors with `index.reconstruct()`, mapped to `chunk_id` through `chunks.embedding_id`;
    - report three counts: vectors with no chunk row, chunk rows with no vector, mapped points;
    - re-embed only the chunk rows with no vector (PyTorch FP32, the same space).
  - The crawl then writes chunks + queue rows and reconciles. FAISS is still written as well until the cutover, so a rollback is a flag.
  - Measure the full re-embed throughput.
- **Phase 2 (shadow, then cutover):**
  - Shadow-compare RAG and `l1_search` through the two adapters.
  - Pass the gates, then switch reads to the port.
  - Migrate the consumer inventory, and land the writer test that replaces DBT-43's.
  - Stop the FAISS writes.
  - The restore drill and the outage drill pass before `NEWS_L1/`/`NEWS_L2/` are deleted. That deletion is the one-way door.

## Pre-registered gates (ADR-035)
- **Vector recall:**
  - Qdrant at full scale, `Recall@10 >= 0.95` against exact cosine, on `>= 50` real queries;
  - measured both unfiltered and with the filters the app sends (7-day window, source, topic).
- **Backfill complete:** the Qdrant point count equals the chunk rows with a vector, and 0 are unmapped after Phase 1.
- **RAG quality parity (Phase 2 cutover):** top-5 card parity against the `IndexFlatL2` baseline. This is an equivalence check; `judge_panel.py` has no RAG task.
  - **Queries:** the same `>= 50` real queries as the recall gate, each run unfiltered and with its filters, plus the 14 `replay_rag_answers.QUESTIONS` (follow-ups included).
  - **Repeatable runs:** both arms run in one process through `QueryProcessor.candidates()`, on the same corpus snapshot, with a fixed `today` and the follow-up rewriter off.
  - **Bar:** mean top-5 overlap across queries `>= 0.95`, and `<= 1` displaced card on any query.
- **Latency and footprint (gates):**
  - **after Phase 0:**
    - Postgres FTS warm p95 `< 450 ms`;
    - cold `DocFrequency` `< 5 ms`.
  - **after Phase 2:**
    - **dense path during a crawl's save:** p99 `< 200 ms`, where the dense path is each query encode plus each Qdrant call, `_about_first` excluded. The whole request is not gated here, because cold Postgres FTS (`1.8–4.1 s`) is outside this ADR.
    - **whole `retrieve()` warm p95 `< 500 ms`** on the standalone questions of the parity set, rewriter off. A follow-up's rewrite is a model call and is not part of search.
    - **web private commit `<= 3 GB`** (Qdrant excluded), measured after 100 queries;
    - **web cold start `< 30 s`**, with no index load. The `< 5 s` bar needs the encoder decision; see "Split out".
- **Latency (measured and recorded, not gated):**
  - `_about_first`'s live headline batch;
  - cold-cache `retrieve()` p95 after Phase 0 and after Phase 2;
  - the page-in effect (Phase 0).
  - These shape later work, but a user does not feel them apart from the whole-search gate.
- **Sync:**
  - the queue is empty after each scheduled crawl's reconcile;
  - the consistency check reports 0 count and 0 payload mismatches after a reconcile, for 3 consecutive nights.
- **Outage drill:** stop the container during a crawl and a query.
  - `retrieve()` returns FTS-only cards with no error;
  - `/api/health` reports `dense: unavailable`;
  - the crawl ends `completed` with its rows queued;
  - after a restart, one `reconcile_index.py` drains the queue to 0.
- **Restore drill:** a snapshot copied out of WSL2, restored into an empty Qdrant, passes the consistency check; its duration is recorded.
- **No `/entitas` regression:** `scripts/check_timeline_p95.py` stays `< 1 s` cold p95 (SYS-262).

## Split out: the ONNX encoder (its own ADR, only if needed)
Draft 4's Decision 5 and Phase 3 left this ADR by owner decision (2026-12-05).
- **Why:** Phase 2 alone removes about `10–16 GB` from the web process. What ONNX would buy (a cold start from `~22 s` to under `5 s`, and part of `_about_first`) is not felt by users today.
- **Trigger:** the whole-search gate misses after Phase 2, or the owner wants the `< 5 s` cold start.
- **Requirements that ADR inherits:**
  - **every** MiniLM caller switches together:
    - the crawler's encoder;
    - `newsletter_app.py:105` (`HuggingFaceEmbeddings`);
    - `newsletter_generator.py:586` (`SentenceTransformer`);
    - the web;
    - every script that embeds into the collections;
  - the collection's `{runtime, precision}` record makes a mixed write refuse (Decision 4);
  - the draft 4 parity gates still apply:
    - per-vector cosine `>= 0.995` at the 1st percentile;
    - ONNX query `Recall@10 >= 0.95` against PyTorch;
    - mean signed score bias `< 0.005` on 5,000 stored chunks.
  - INT8 only if it passes them; otherwise FP32.
  - e5-large (the probe, `EVENT_VEC`) is a different encoder and is out of scope.

## Consequences
- **What users notice:**
  - the stalls end with Phase 2, and the cold-word spikes with Phase 0;
  - the host stops running near its memory limit (web `16.6 GB` → `<= 3 GB`; the crawl drops its `~7.6 GB` copy);
  - a vector-store outage shows as keyword-only results, not empty ones;
  - warm per-question speed barely changes (`~250–450 ms`, held by FTS), and that is acceptable (see Context);
  - **cold-cache queries can still take seconds:** Postgres FTS is `1.8–4.1 s` cold, and this ADR does not change that.
- **Scaling:**
  - removes `12 GB` of FAISS/pickle files and the `.tmp`/`.commit`/`.lock`/generation failure surface;
  - fits `10M–30M` chunks on this host.
- **Code:**
  - about 15 modules and 17 maintained scripts change or retire (see the inventory);
  - one writer (the reconciler) replaces about 20 writers that each needed the run lock, the generation check and the journal.
- **New operational work:**
  - one Qdrant container;
  - its snapshots and the copy out of WSL2;
  - the restore and outage drills;
  - the queue-age line;
  - a Postgres-to-Qdrant consistency check.
- **Cost:**
  - `$0` in licences;
  - about 10 tickets: Phase 0, 1–2; Phase 1, about 4; Phase 2, 3–4;
  - the `2.62M` existing vectors are reused through `reconstruct()`, and only unmapped rows are re-embedded.

## Alternatives rejected
- **One FAISS `IndexIDMap2(IVF1024_SQ8)` keyed by `chunk_id`, no pickle, mmap-loaded:**
  - It removes the `42 s` unpickle and most of the RAM. It supports `remove_ids` and `IDSelector` filters, and recall is `0.982` at nprobe 64, measured.
  - Rejected because it is still files shared by the crawler, the web and the scripts. The run lock, generation and journal machinery stays, and that machinery is where the scar tissue comes from. Only a server removes it.
- **Monthly-sharded FAISS (`IVF-SQ8`/`HNSW-SQ8`) without `index.pkl`:** it needs custom shard routing, cross-shard merging, compaction and Windows file locks, and filtered search stays slow.
- **One unsharded FAISS `HNSW-SQ8` index:** FAISS cannot delete from HNSW (SYS-54 deletes daily), and its filtered search is weak.
- **Postgres 17 + `pgvectorscale` + ParadeDB BM25:**
  - It ties RAG to a risky PG 12 → 17 upgrade with third-party Rust extensions.
  - Vector scans would compete with `/entitas` for `shared_buffers` (`908 ms` DB-cold against the `1,000 ms` bar).
  - Backup size alone is not a reason: `pg_dump --exclude-table-data` handles it.
- **`IndexIVFPQ` (`48×8`):** `Recall@10 = 0.698` on real `NEWS_L2` vectors.
- **L2 retention-window truncation only (SYS-41 prior a):** it drops historical recall instead of fixing `O(N)` scaling.
- **Qdrant sparse lexical search now:** there is no user-facing need, and ADR-006 parity is a project of its own. Deferred with a trigger (Decision 6).
- **Several writers, each ordering its own Qdrant calls (draft 4):** a payload writer and the sweeper could interleave, leaving stale payload or a resurrected point. The single reconciler, run under the lock, removes the ordering rules.

## Draft history
- **Draft 2:**
  - latency gates split by phase;
  - sparse lexical search deferred;
  - UUID → `chunk_id` backfill mapping;
  - snapshots and the restore drill;
  - the ADR-013 and SYS-208 signals kept;
  - rescoring on;
  - encoder parity at result level;
  - the pgvector and FAISS HNSW rejections.
- **Draft 3:**
  - the `chunk_status` flips replaced by a state table (HOT);
  - gates moved per phase;
  - the dual-copy reload stopgap dropped;
  - the named volume pinned;
  - deterministic top-5 parity instead of the judge panel.
- **Draft 4:**
  - an outbox queue instead of the ledger;
  - the sweeper under the run lock;
  - the duplicate check on the DBT-09 key;
  - a defined parity run;
  - sub-path latencies recorded, not gated.
- **Draft 5 (CTO + architect review, owner-approved 2026-12-05):**
  1. Consumer inventory added (18 modules, about 44 scripts) with a disposition each; port methods added for the L1 date window, lead vectors, scroll/count and health.
  2. DBT-43's run-lock test replaced by a one-writer test on the port's write methods.
  3. The outbox has reconcile semantics, and the reconciler is the only Qdrant writer. Payload and delete writers enqueue, so the `set_payload` side channel and the delete-ordering rule are gone. The queue rows carry `chunk_level`.
  4. A failure-mode table: Qdrant down means FTS-only and visible, a stuck queue alarms past `26 h`, an encoder mismatch refuses.
  5. Memory measured (web `16.64 GB` commit, `12.93 GB` free); the reload's existing dual-copy peak noted; the page-in hypothesis added.
  6. Gates: the dense path p99 during a save replaces "0 requests > 5 s"; whole `retrieve()` is gated on standalone questions with the rewriter off, after Phase 2 alone; web commit `<= 3 GB` and cold start `< 30 s` replace RSS `< 1 GB` / `< 5 s`.
  7. The ONNX encoder is split out, with its inherited requirements (every MiniLM caller; runtime/precision refusal).
  8. Snapshots are copied out of WSL2 and the last 7 kept; an outage drill is added.
  9. The FAISS `IndexIDMap2(IVF-SQ8)` + mmap alternative is named and rejected.
  - CTO: Phase 0 now; Phases 1–2 by the memory trigger; the encoder split.

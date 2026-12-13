---
name: verify-index-queue
description: Model-check (TLA+/TLC) the chunk_index_queue outbox and the single Qdrant reconciler of ADR-040 P1-c (SYS-293), the promise that once the queue is empty Qdrant matches Postgres for every chunk. Use before handing off any change to index_reconciler.py (including IndexReconciler.backfill), the chunk_index_queue triggers or migrations, enqueue_chunks, save_newsdetails, save_chunks, the run lock, or any new caller of reconcile() or new writer of chunks/articles/sitemaps payload columns; and when Qdrant and Postgres disagree and you need to know whether the protocol allows it.
---

# verify-index-queue

## What is verified

**The promise:** a row in `chunk_index_queue` means "make Qdrant match Postgres for this chunk". So wherever Qdrant disagrees with what a reader relies on, a row is still queued, and the next reconcile repairs it.

**The harm if broken:** the queue is empty, nothing will ever reconcile the chunk again, and dense search silently returns one of these:
- a deleted chunk;
- no hit for a saved article;
- a stale topic or date, so a payload filter misses the article.

Three invariants in `model/IndexQueue.tla` state the promise:

| Invariant | In words |
| --- | --- |
| `NoGhostPoints` | A deleted chunk's point is gone from Qdrant, or the chunk is queued. |
| `NoMissingPoints` | A chunk of a saved article has a point, or is queued. |
| `PayloadMatches` | That point carries the article's `topic` and the sitemap's `posted_at`, or is queued. |

Chunks whose sitemap has no article are exempt: readers drop those hits (ADR-005).

**Status at sync (d229092):** all three **pass** on HEAD, with and without the SYS-294 backfill (`IndexReconciler.backfill`; SYS-304 deleted its script `scripts/backfill_qdrant.py`, and nothing calls it now) taking part, and `fixed_overrides` is empty. The backfill writes Qdrant without acking the queue and only under `.scheduled_crawl.lock`; either guard removed breaks `NoGhostPoints`. The two findings of the first sync (622a6e4) are fixed:
- **SYS-300 (#616).** `save_newsdetails` enqueues the sitemap's chunks in the article's transaction, so a chunk reconciled before its article row existed gets the topic on the next reconcile.
- **SYS-301 (#617).** `DataFlowRepositoryImpl.reconcile_index` runs each reconcile inside `run_lock.reconcile_lock()`, so a manual crawl, `scripts/reconcile_index.py` and a scheduled crawl never reconcile at the same time.

## Does my change touch it?

```powershell
git diff --name-only 7f52b132bd914aedba448c3152c1476fb7db57e5 -- (Get-Content .claude\skills\verify-index-queue\coverage.json | ConvertFrom-Json).files.PSObject.Properties.Name
```

Run the check in any of these cases:
- that command lists a file;
- you add a migration that creates or drops a trigger on `chunks`, `articles` or `sitemaps`;
- you add a caller of `reconcile()`;
- you add code that writes `chunks` rows, `articles` rows or `articles.topic`, or `sitemaps.posted_at`/`sources`/`crawl_status`/`fetch_failures`.

## Run

```powershell
venv\Scripts\python.exe .claude\skills\verify-index-queue\check.py --mutants   # ~30 s, exit 0 = as expected
venv\Scripts\python.exe .claude\skills\verify-index-queue\check.py --facts     # only what it read from the code
```

**Needs:** Java 11+ on PATH (Java 21 tested). The first run downloads `tla2tools.jar` v1.7.4 from the tlaplus GitHub release into `.tools/` (gitignored) and checks its pinned sha256.

**What it does:**
1. **Reads facts from the code**, not from you. It finds:
   - the triggers left in place after applying `scripts/migrate.py`'s `MIGRATIONS` in order;
   - whether each enqueue site has the `GREATEST(clock_timestamp(), enqueued_at + interval '1 microsecond')` guard;
   - the ack SQL in `_delete_queue_rows`;
   - whether `reconcile()` calls `_fetch_queue_batch` before `_load_chunk_state`;
   - whether every caller of `.reconcile(` runs in a process that holds `RunLock`, or makes the call inside `with RunLock(..)` / `with reconcile_lock(..)`;
   - whether every caller of `.backfill(` (SYS-294) runs in a process that holds `RunLock`, and whether `IndexReconciler.backfill` leaves `chunk_index_queue` alone (no queue SQL, no `_fetch_queue_batch` / `_delete_queue_rows` / session).

   It prints each fact with its evidence and marks any that differ from `facts_at_sync`.
2. **HEAD:** runs one TLC pass per invariant with those facts and compares each result with `expected.json["head"]`.
3. **Fixed:** runs HEAD's facts plus `fixed_overrides` (the fixes of the ticketed findings). All invariants must pass.
4. **Backfill:** runs the fixed model again with `IndexReconciler.backfill` taking part (`BackfillRuns = TRUE`). All invariants must pass.
5. **`--mutants`:** on the fixed model, removes one guard the code has at a time. Each removal must be caught. The guards are the ack's `enqueued_at` match, fetch-before-load, the `GREATEST` guard, the enqueues on chunk insert/delete, article insert, topic and posted_at updates, and the single reconciler. The backfill's two guards (it holds the lock, it leaves the queue alone) are removed on the model with the backfill taking part.

Results, the generated `.cfg` files and a plain-words trace of every counterexample stay in `.claude\skills\verify-index-queue\.runs\<timestamp>\<run>\` (`tlc.out`, `trace.txt`).

**Reading a result:** read every TLC result with the pstack **`/statechart`** skill. For a violation, it tells the shortest path as plain steps. For a pass, it draws how the system moves between states. `trace.txt` is the quick version, one line per step: the action, which is a function in the map below, then what that step changed.

## Real bug or modelling error?

A new violation is a **bug** when every step of the trace maps to code that can run in that order. Check each step against the map below, and ask whether that order is reachable: a crawl batch, a script, a crash or a second process.

It is a **modelling error** when a step does something the code cannot do. Examples:
- a writer that in the code holds a lock the model does not give it;
- two actions that the code runs in one transaction.

Fix the model, never `expected.json`, in that case, and say why in the commit.

| Model action | Code |
| --- | --- |
| `InsertChunk` | `SQLAlchemyChunkDataSource.save_chunks` → `trg_chunks_enqueue_index` + `enqueue_chunks()` |
| `DeleteChunk` | `delete_chunks_for_sitemaps` / `delete_for_sitemaps` (SYS-54 `discard_terminal_embeddings`: since SYS-304 a direct row delete, no vector deletion before it), `store_repair`, rechunk, `dedupe_chunks.py` → trigger on DELETE |
| `InsertArticle` | `SQLAlchemyArticleDataSource.save_newsdetails` (INSERT .. ON CONFLICT DO NOTHING; enqueues the sitemap's chunks with `enqueue_chunks()` in the same transaction, SYS-300) |
| `DeleteArticle` | `requeue_cascaded_articles.py`, `settle_out_of_scope_links.py`, `dedupe_sitemap_links.py` |
| `UpdateTopic` | probe backfill → `trg_articles_topic_enqueue_index` |
| `UpdatePosted` | `repair_posted_at_from_url.py` and friends → `trg_sitemaps_payload_enqueue_index` |
| `MarkTerminal` / `ClearTerminal` | `mark_sitemaps_status('rejected_filter')`, `increment_fetch_failures` / `reset_fetch_failures.py` |
| `Fetch` → `Load` → `Write`* → `Ack` | `IndexReconciler.reconcile`: `_fetch_queue_batch`, `_load_chunk_state`, one `upsert`/`set_payload`/`delete` per chunk, `_delete_queue_rows` |
| `Fail` | `ChunkSearchUnavailable` / `EncoderMismatchError` break, or a killed process: queue rows kept, writes already done stay |
| `BackfillStart` → `BackfillRead`* / `BackfillWrite`* → `BackfillEnd` | `IndexReconciler.backfill` (SYS-294): a caller reads chunk rows by keyset (a live row is kept to write) and `backfill` upserts each from the row as read and never touches the queue; a caller must hold `RunLock`. `scripts/backfill_qdrant.py` was the only caller and SYS-304 deleted it, so the full re-embed is now the enqueue-all plus `reconcile_index.py` runbook (OPERATIONS.md); the model keeps the action for the next caller |
| reconcilers `locked` / `unlocked` | `scripts/reconcile_index.py` and `run_scheduled_crawl.py` (hold `RunLock`), and `DataFlowRepositoryImpl.reconcile_index` (each reconcile inside `reconcile_lock()`, SYS-301) / none since SYS-301: a new `.reconcile(` caller outside a lock makes one |

A new **bug**:
1. File it with `/write-ticket`: the trace in the code's words, and the failing invariant.
2. Set that invariant to `{"result": "fail", "ticket": "<ID> (#N)"}` in `expected.json`.
3. Add the fix's fact to `fixed_overrides`.
4. Re-run until it exits 0.

## When a change is intended

- **A finding's fix lands** (e.g. SYS-300 adds a trigger on `articles` INSERT):
  - `--facts` shows the fact flipped, and HEAD's invariant now passes, so the check fails with "a tracked finding no longer reproduces".
  - Set that invariant to `pass`, drop the fact from `fixed_overrides` and update `facts_at_sync`.
  - Re-read the covered code at the new commit and move `coverage.json`'s `sync_commit` to it.
  - The fix's ticket quotes the run.
- **Code moved, and a fact cannot be read** (exit 2, `FACT UNREADABLE`): update `code_facts()` in `check.py` to read the new shape, and update `coverage.json`'s file/function list.
- **A new writer or step** that the map above does not have: add an action to the model and a fact to `code_facts()` before trusting a pass.
- Move `sync_commit` forward only after you have re-read every covered file at the new commit and confirmed the map above still describes it. The unit test `tests/unit/test_ops69_acceptance.py` checks that every covered file and name still exists and that `sync_commit` is an ancestor of HEAD.

## Scope and assumptions

**Scope:**
- one sitemap, 2 chunks, 2 topics, 2 dates;
- at most 5 enqueues (`MaxClock`) per behaviour;
- 1 reconciler, or 2 when a caller is unlocked.

At that scope TLC explores every interleaving: about 1.2 million distinct states on the fixed model. A pass says nothing beyond it, though the protocol is per-chunk and per-sitemap, so small counts are where its orders show up.

The runs with the backfill taking part (`BACKFILL_SCOPE`) use **1 chunk**: about 320,000 distinct states. With 2 chunks TLC ran past 11 minutes at 4.5 GB without finishing. The backfill reads a chunk's row and later upserts it, so its race is with that chunk's own writers and the reconciler, which 1 chunk already holds.

**Assumed true, not checked:**
- **Each Postgres writer is one committed transaction.** The change and its trigger's enqueue commit together, and READ COMMITTED means the reconciler sees whole transactions.
- **The ack's `WHERE ... enqueued_at = :value` sees the latest committed row.** If a re-enqueue commits while the DELETE waits on it, Postgres re-checks the WHERE against the new row and deletes nothing. This is Postgres's documented READ COMMITTED behaviour.
- **Chunk ids are never reused** (BIGSERIAL).
- **Qdrant applies each call it acknowledges.**

**Not modelled:**
- `chunk_level` (levels share the id space; the queue row carries the level);
- the pre-migration path (queue table missing, so enqueue is skipped: SYS-293 B1 #611);
- `sitemaps.sources` changes (the same trigger and function as `posted_at`);
- the encoder-mismatch refusal beyond `Fail`;
- the read path (`retrieve`, FTS);
- the FAISS commit protocol (SYS-56/60): retired. SYS-304 deleted the FAISS writers, so no process writes a vector store but the reconciler.

## Maintenance

Use the pstack `/maintain-formal-verification-skill` skill to bring this back in line after changes that did not run it.

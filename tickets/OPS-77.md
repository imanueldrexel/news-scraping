# OPS-77 (#635) -- ADR-040: nightly index upkeep -- bounded queue sweep, Postgres-vs-Qdrant check, daily Qdrant snapshots, and dense + 26 h queue-age alarm on the health line
Status: in-dev
Round: 0 / 3
Red commit: f9f2ea8
Fix commit: 1ce5de6
Red-test fix commit: 1eb6946 (two AC1 age checks; see Dev log)
Contract frozen: 2026-12-09

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a 1,000-row backlog and a time budget that lets 2 batches finish, when `reconcile_index.py --max-minutes` or the crawl's end-of-run drain (`INDEX_DRAIN_MAX_MINUTES`) runs, then: exactly 2 batches are reconciled and acknowledged, and the rest stay queued; `remaining` and the oldest age are printed, or noted for the crawl; the exit code is `0`. | tests/unit/test_ops77_acceptance.py::test_ac1_* (reconcile max_seconds/clock, reconcile_index.py --max-minutes, crawl drain note, non-positive budget exit 2) | yes |
| AC2 | unit | Given Postgres chunks and a fake Qdrant with one missing point, one extra point and one payload mismatch per level, when `check_store_consistency.py` runs its Qdrant section, then: it prints per level `live_chunks`, `qdrant_count`, `missing`, `extra` and `payload_mismatch` (`sitemap_id`, `posted_at`, `topic`, `source`), plus the queue size and oldest age; it exits `1`, and `0` when every count is `0`; it calls no port write and passes `test_vector_writer_guard.py`. | tests/unit/test_ops77_acceptance.py::test_ac2_* (drift exit 1, clean exit 0, queued-diff exclusion, streamed merge-join, Qdrant unavailable, --json report, writer guard) | yes |
| AC3 | unit | Given the daily health run, when any of these holds, then the Telegram message is sent and names each cause; with all four clean, it carries one `dense=ok queue=<n> oldest=<h>h` line: the oldest `enqueued_at` is older than `26 h`; `health()` is not `ok`; `backup_qdrant.py --check` fails; the last nightly consistency counts are not `0`. | tests/unit/test_ops77_acceptance.py::test_ac3_* (each cause alone, all four in one message, young queue, dense=ok printed/logged/next to trigger line, never raises) | yes |
| AC4 | unit | Given `scripts/run_scheduled_index_upkeep.py` with mocked steps, when it runs, then: it waits for and takes `.scheduled_crawl.lock` (`--wait-for-crawl`, as the 21:00 extraction does); it runs the bounded sweep, the consistency check and `backup_qdrant.py`, in that order; it writes one `crawl_log` row with their counts, and exits non-zero when a step fails. | tests/unit/test_ops77_acceptance.py::test_ac4_* (wait then lock held per step, order, backup after check failure/drift, one crawl_log row, exit 1/2) | yes |
| AC5 | run: 3 | After the nightly task is registered, each of three consecutive nights shows: the queue at `0` after the sweep; `0` count and `0` payload mismatches on both levels; a new snapshot per collection in `backups/qdrant/`, with the newest 7 kept; `dense=ok` on the next morning's health line. | 3 nights after the owner registers the 01:30 WIB task: crawl_log task='index_upkeep' notes, backups/qdrant/, 05:30 dense=ok line | no (task not registered: owner's go) |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops77_acceptance.py -q`

## Out of scope
- The read cutover and `/api/health`'s `dense` field (SYS-303); stopping the FAISS writes and removing the FAISS half of `check_store_consistency.py` (SYS-304);
- The outage and restore drills, and deleting `NEWS_L1/`/`NEWS_L2/` (SYS-305);
- Changing the queue triggers, embedding throughput or the ONNX encoder; repairing mismatches automatically (the sweep plus `repair_store_consistency.py` by hand).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-09 (red f9f2ea8, fix 1ce5de6, red-test fix 1eb6946). Locked Shape A:
  - One process holds one `RunLock(purpose="index_upkeep")` and runs `_sweep`, `_check` and `_backup` in-process. `reconcile_index.py` stays non-reentrant (SYS-301).
  - The 01:30 WIB slot (3 h limit, `--wait-for-crawl 90 --max-minutes 120`) is documented but **not registered (owner's go)**.
  - Diffs whose chunk is still queued are counted as `queued_diffs`, not drift. The backup runs even when the check fails or finds drift. `INDEX_DRAIN_MAX_MINUTES` defaults to 15.
  - New code: `newscrawler/tools/index_consistency.py` (streamed merge-join, keyset pages without `text_content`), `newscrawler/tools/index_upkeep.py` (note writer/reader, `dense_status`) and `scripts/run_scheduled_index_upkeep.py`.
  - Changed: `reconcile(max_seconds, clock)`, which checks the deadline at the top of the loop, before the fetch; `ReconcileResult.batches`/`budget_exhausted`; `reconcile_index.py --max-minutes`; the crawl drain note; `check_store_consistency.py --qdrant [--json]` (`gather_counts`/`CHECK_KEYS` untouched); the health check's `_dense_status`; OPERATIONS.md.
  - Red run before any prod change: 35 failed, 3 passed. The 3 pass on the base because argparse exits 2 on the then-unknown `--max-minutes`, and the no-budget call is unchanged.
  - **Red-test fix 1eb6946 (coordinator option A, qa-rules rule 10).** `_backlog()` dated its rows from the module-import `NOW`. After two 256-row batches the oldest remaining row is row 513, so its true age is 30 h - 513 s = 29.86 h, plus the time since collection. Both AC1 age checks wanted about 30 h (`29.9 < age < 30.5`, regex `oldest ... 30.x h`), so they were red for correct code, and the script check passed in the full suite only when collection took more than 2.5 min.
  - That fix reads the clock inside `_backlog()` and bounds the age to `29.5 < age < 30.2` h for `reconcile_index.py` (prints `29.86h`) and to `29.8`-`30.0` h for the crawl note (prints `29.9h`). It changes only those 3 lines. `git diff f9f2ea8..HEAD -- tests/unit/test_ops77_acceptance.py` shows exactly them.
  - Regression fixed inside 1ce5de6: `test_crawl_log_orphans.py::TestHealthCheck::test_main_sends_the_line` counted the new dense alarm as a send in a unit run with no Postgres or Qdrant. It now patches `_dense_status` clean, as the `_dense_clean` autouse fixture does in `test_run_scheduled_health_check.py`.
  - Verification at 1eb6946, run one after another:
    - `ticket.py verify OPS-77`: 38 passed, exit 0.
    - The 11 named suites: 287 passed.
    - `python -m newscrawler.tools.repo_rules`: exit 0, empty output.
    - `check.py --mutants`: RESULT OK. NoGhostPoints, NoMissingPoints and PayloadMatches pass at 1,175,344 states; the backfill model passes at 322,072; 11/11 mutants are caught. SingleReconciler now lists `scripts/run_scheduled_index_upkeep.py` among the locked callers; no model or `expected.json` change.
    - tests/unit: 5474 passed, 6 skipped (628 s).
  - Notes for QA:
    - `scripts/experiments/qa_2026-12-08/sys293_mutants.py:43` (M10) still matches: the no-budget call line in `reconcile_index.py` is unchanged.
    - The worktree's TLA+ jar was copied from the main checkout's skill `.tools/`, because the download failed on SSL; `check.py` checks its sha256.
    - Not covered by any AC: a completed `index_upkeep` row from days ago still reads clean, so a task that stops firing keeps `dense=ok`. Candidate follow-up.
  - AC5 waits for the owner to register the task.

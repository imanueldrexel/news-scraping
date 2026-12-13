# OPS-81 (#645) -- A full disk during a full_text batch save is swallowed: the source reports ok and no disk-full alert is sent
Status: in-qa
Round: 0 / 3
Red commit: fd7406b
Fix commit: 0c5dc44, a2640bf (Interrogate F1-F6)
Contract frozen: 2026-12-13

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a full_text crawl whose batch save raises `OSError` errno 28, when the scheduled crawl reports, then its extra message names `disk full: <source>`. | tests/unit/test_ops81_acceptance.py::test_ac1_* (errno 28 with text, bare, empty strerror; winerror 112 on win32) | no |
| AC2 | unit | Given a full_text crawl whose batch save raises a database `DiskFull` error, when the scheduled crawl reports, then its extra message names `disk full: <source>`. | tests/unit/test_ops81_acceptance.py::test_ac2_* (raw, no-marker-text, SQLAlchemy long and DBAPIError, message-less `.orig` wrapper, article commit) and the batch-2 / 200-char tests | no |
| AC3 | unit | Given a batch save that raises any other error on batch 1 of 2, when the source is crawled, then batch 2 is still saved and the source's result is `ok`, as today. | tests/unit/test_ops81_acceptance.py::test_ac3_* (RuntimeError, SQLAlchemy non-DiskFull, EACCES) | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops81_acceptance.py -q`

## Out of scope
- The sitemap phase, and the per-row save failures inside the repository.
- Free-space alarms (OPS-78) and the wording of the OPS-79 message.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-14 dev (Interrogate F1-F6, from 1aa2ddc). Fix a2640bf, regressions `tests/unit/test_ops81_regressions.py`. Status in-qa; nothing pushed; `status: ready-for-qa` on #645.
  - Interrogate: two cross-vendor reports converged on six findings (the reports themselves are held by the coordinator). F1 a SQLAlchemy statement wrapper's text embeds scraped `[parameters]` (false positive) and `errno 28`/`winerror 112`/`diskfull` matched inside `[Errno 280]`, `[WinError 1120]`, `NotDiskFull`; F2 a bare `DiskFullError` message was not recognised; F3 the worker detail could lose every marker (D4 masking, marker-less `OSError(28)`); F4 the LIFO walk let a deep `__context__` chain starve `.orig`/`__cause__`; F5 hostile attributes and a broken `__str__` crashed the detector, and `crawl_log.error_msg` lacked "disk full"; F6 `winerror 39` and `EDQUOT` missed.
  - Fix: `core/disk_full.py` (still imports `errno` and `re` only; `DISK_FULL_MARKERS` verbatim, `source_worker.DISK_FULL_MARKERS is core.disk_full.DISK_FULL_MARKERS`): wrapper text skipped, boundary-safe regex built from the markers, `DiskFullError` short-circuit, BFS walk (32 nodes, cycle-safe), guarded attribute reads, `safe_exc_text`, winerror (112, 39), errno {ENOSPC, EDQUOT}. `source_worker._worker_loop` prefixes `DiskFullError: ` when a disk-full error's detail names no marker, and formats a broken `__str__` safely. `crawler_service_impl` raises `DiskFullError("disk full saving batch N of <site>: <safe detail>")`.
  - Red/green: the 65 regressions on a `git archive 1aa2ddc` scratch copy (deleted): `49 failed, 16 passed`; on a2640bf: all pass (F1..F6 each have failing cases on 1aa2ddc).
  - Verification at a2640bf (`QDRANT_URL=http://127.0.0.1:1`): `scripts/ticket.py verify OPS-81` `19 passed`; run_lock + ops81 acceptance + ops81 regressions + ops71 acceptance + ops71 core layer + dbt92: `165 passed, 8 warnings`; full `pytest tests/unit` (includes test_run_lock): `5867 passed, 6 skipped, 28 warnings` (14:36); `repo_rules.check_all('.')` `[]`; `core/disk_full.py` AST imports `{errno, re}`.
  - Empty diffs: `git diff fd7406b..HEAD -- tests/unit/test_ops81_acceptance.py`; `git diff 950f11c..HEAD -- scripts/run_scheduled_crawl.py newscrawler/application/ newscrawler/infrastructure/services/crawler_service.py newscrawler/domain/services/crawler_service.py`.
  - Note: `pytest tests/unit/test_run_lock.py tests/unit` collects only test_run_lock (36 tests) in this pytest; run `pytest tests/unit` for the full suite.
- 2026-12-13 dev (from 950f11c; Shape A). Red fd7406b, fix 0c5dc44. Status stays in-dev: cross-vendor Interrogate is next. Nothing pushed; #645 not edited.
  - On the red commit's file over the unmodified base 950f11c: `16 failed, 3 passed` (with `test_run_lock.py`: `16 failed, 39 passed`). The 3 passes are the AC3 guards. The 16 are AC1 (4), AC2 (6), batch 2 after batch 1 saved, 200-char survival, and the four `core.disk_full` import tests. The AC1/AC2 failures are assertion failures on `len(notified) == 2` (the base sends only the summary), not harness errors.

### Design calls
- D1: a disk-full batch fails the source (`failed`, exit 1). AC3's "as today" covers only other errors, and the issue calls `ok` with `saved=0` the defect.
- D2: later batches are not attempted; each would fetch pages for minutes and then fail the same way. Batch 1's committed rows stay committed and stamped `saved`.
- D3: the end-of-run bookkeeping is skipped (`_record_fetch_failures`, `_discard_terminal_embeddings`, filter stats): no fetch-failure strikes this run, and all of it would write to the same full database. SYS-57 re-runs the discard at the next start.
- D4: known limit: if the `finally` flush in `deferred_embeddings` also raises a non-disk error, that exception replaces the `DiskFullError` (it survives only as `__context__`). Low risk: a flush on a full disk raises ENOSPC itself.
- The detector, `newscrawler/core/disk_full.py` (imports `errno` only): `is_disk_full` walks `exc`, `.orig`, `__cause__`, `__context__` (at most 32 nodes, cycle-safe) for `errno == ENOSPC`, a bare one-argument `OSError(ENOSPC)` (`.errno` is None), `winerror == 112`, `pgcode == "53100"`, a class named `DiskFull` in the MRO (core does not import psycopg2), or a marker in the text. `DiskFullError` lowercases to `diskfullerror`, so the worker's `TypeName: ...` detail always matches. `DISK_FULL_MARKERS` moved verbatim from `source_worker.py` and is re-exported there (same object), so `run_scheduled_crawl.py`, `clip_detail` and the OPS-79 tests are untouched.

### Verification at 0c5dc44
- `pytest tests/unit/test_run_lock.py tests/unit/test_ops81_acceptance.py`: `55 passed`.
- G1 (run_lock, ops81, ops79 acceptance + regressions, run_scheduled_crawl, source_worker): `246 passed, 1 warning` (baseline 227 + 19 new).
- G2 (crawler_service files): `144 passed, 2 warnings` (baseline 144).
- G3 (run_lock, ops71 acceptance + core layer, dbt92; `repo_rules.check_all`): `81 passed, 8 warnings` (baseline 81).
- `scripts/ticket.py verify OPS-81`: see the commit that follows; counts in the hand-off.
- The full `tests/unit` was not run in this in-dev pass (13 minutes; the host stays quiet ahead of SYS-307's live AC4/AC5). Run it once before QA.
- `git diff dev..HEAD -- scripts/run_scheduled_crawl.py newscrawler/application newscrawler/domain/services/crawler_service.py`: empty. `git diff fd7406b..HEAD -- tests/unit/test_ops81_acceptance.py`: empty.
- No prod database, `:6333`, `:8000`, Docker, Telegram or main `logs/` contact; no `.env` copied.

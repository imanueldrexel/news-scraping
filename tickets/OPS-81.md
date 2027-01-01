# OPS-81 (#645) -- A full disk during a full_text batch save is swallowed: the source reports ok and no disk-full alert is sent
Status: qa-passed
Round: 1 / 3
Red commit: fd7406b
Fix commit: 0c5dc44, a2640bf (Interrogate F1-F6)
Contract frozen: 2026-12-13

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a full_text crawl whose batch save raises `OSError` errno 28, when the scheduled crawl reports, then its extra message names `disk full: <source>`. | tests/unit/test_ops81_acceptance.py::test_ac1_* (errno 28 with text, bare, empty strerror; winerror 112 on win32) |yes |
| AC2 | unit | Given a full_text crawl whose batch save raises a database `DiskFull` error, when the scheduled crawl reports, then its extra message names `disk full: <source>`. | tests/unit/test_ops81_acceptance.py::test_ac2_* (raw, no-marker-text, SQLAlchemy long and DBAPIError, message-less `.orig` wrapper, article commit) and the batch-2 / 200-char tests |yes |
| AC3 | unit | Given a batch save that raises any other error on batch 1 of 2, when the source is crawled, then batch 2 is still saved and the source's result is `ok`, as today. | tests/unit/test_ops81_acceptance.py::test_ac3_* (RuntimeError, SQLAlchemy non-DiskFull, EACCES) |yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops81_acceptance.py -q`

## Out of scope
- The sitemap phase, and the per-row save failures inside the repository.
- Free-space alarms (OPS-78) and the wording of the OPS-79 message.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | -- | The 32-node bound of the walk is not pinned: `_MAX_NODES` 31, 33, 8 and unbounded all survive the dev suite. A scratch test (31 context hops found, 32 not) passes at HEAD and kills all four. | noted |
| N2 | 1 | NIT | -- | A broken `__str__` with no other evidence is untested in the detector and in the worker: dropping the guard (`DF13`) or using `str(e)` in the worker (`SW3`) survives. HEAD is safe (scratch tests pass at HEAD, kill both). | noted |
| N3 | 1 | NIT | -- | Untested negatives, each correct at HEAD: `ValueError(28)` is not a disk error (OSError guard), a hostile `statement` property, an unhashable `.errno`, the worker adds no `DiskFullError: ` prefix when a marker is already present. Scratch tests pass at HEAD and kill the mutants. | noted |
| N4 | 1 | NIT | -- | Wrapper predicate variants (`statement` only, `params` only, `orig` check dropped), the lone `not enough space on the disk` marker (as OPS-79 N3), the `repr` fallback of `safe_exc_text`, the exception type raised by the batch save (`DiskFullError` vs `RuntimeError`: the worker's detail matches either), `from e`, and the batch number and site name inside the message are unpinned. None is an AC. | noted |
| N5 | 1 | NIT | -- | The crawl's own marker test (`run_scheduled_crawl.py:534`, OPS-79, untouched here) is a plain substring, so a detail containing `[Errno 280]` still reads as `errno 28`; the new detector uses word boundaries, the crawl does not. Out of scope (OPS-79 wording); no input seen. | noted |

## QA round 1 (2026-12-14, audited 755fae4) -- PASS
- Preconditions: HEAD 755fae4, worktree clean, Python 3.9.19, #645 `status: ready-for-qa`. `ticket.py held`: SYS-135 (#312) due (not this ticket). All checks ran with `QDRANT_URL=http://127.0.0.1:1`, `PYTHONDONTWRITEBYTECODE=1`.
- Tamper (rule 10): `git diff fd7406b..755fae4 -- tests/unit/test_ops81_acceptance.py` empty. `git diff 950f11c..755fae4 -- scripts/run_scheduled_crawl.py newscrawler/application/ newscrawler/infrastructure/services/crawler_service.py newscrawler/domain/services/crawler_service.py` empty. Diff is 3 source files (disk_full.py new, crawler_service_impl.py +8, source_worker.py), 2 test files, the ledger; Out of scope untouched (no sitemap phase, repository, OPS-78 or OPS-79 wording change).
- Layer: `core/disk_full.py` AST imports `{errno, re}`; `source_worker.DISK_FULL_MARKERS is core.disk_full.DISK_FULL_MARKERS` True; `repo_rules.check_all('.')` `[]`.
- `ticket.py verify OPS-81`: 19 passed. `pytest tests/unit/test_run_lock.py`: 36 passed. run_lock + ops81 acceptance + ops81 regressions + ops71 acceptance + ops71 core layer + dbt92: 165 passed. Full `pytest tests/unit`: 5867 passed, 6 skipped, 28 warnings (15m17s). No DB code or migration changed, so no integration run.
- AC1 (errno 28 batch save -> `disk full: <source>`): acceptance `test_ac1_*` pass; independent probe: `OSError(28, ...)`, bare `OSError(28)`, a `__context__` chain and a real spawned `SourceWorker` child (`DiskFullError`, `OSError(28)`, `OSError(28, 400 chars)`) each give a detail that matches a marker; `RuntimeError("boom")` does not. AC2 (`DiskFull`): a real `psycopg2.errors.DiskFull` and a SQLAlchemy `OperationalError` wrapping one are disk full; an `IntegrityError` whose params contain "errno 28 no space left on device" is not. AC3 (other error): `test_ac3_*` pass; mutant `continue -> raise` and `is_disk_full -> True` go red.
- Mutants (scratch `git archive HEAD` in %TEMP%, deleted in `finally`, worktree untouched): 60 run, 34 red (the cycle-protection mutant hangs and is cut by timeout), 26 survived: N1 (4), N2 (2), N3 (5), N4 (11), and 4 equivalents (`err is None` dropped, `type(args[0]) is int` -> isinstance, `len(args) == 1` -> `>= 1`, tuple membership of an unhashable `winerror`; `SW4` and `SW9` are equivalent: `clip_detail` re-appends any marker it cuts, and `tuple()` of a tuple is the same object). Eleven N1-N3 survivors were killed by 8 scratch tests that pass at HEAD (scratch only, nothing committed). No survivor is a blocker.
- Every fixed behaviour has a red mutant: the SQLAlchemy wrapper text skip, boundary regex (`errno 28`, `diskfull`), `DiskFullError` short-circuit, BFS order, cycle protection, `.orig`/`__cause__`/`__context__` walk, winerror 112 and 39, ENOSPC and EDQUOT, pgcode, `DiskFull` class name, bare `OSError(ENOSPC)`, `DiskFullError: ` prefix and its `not any` test, 200-char survival, `safe_exc_text` in the service, `disk full` in the message, `is_disk_full` in the batch save, non-disk errors still swallowed.
- Isolation: no prod DB, `newsaggregator_test`, `:6333`, Docker, Telegram, `:8000`, or main `logs/` contact; the real-child probe ran against a stub crawler. `git status --short` clean after the run. #645 stays open: the branch is not merged or pushed.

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

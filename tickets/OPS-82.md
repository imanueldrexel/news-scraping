# OPS-82 (#646) -- The 01:30 upkeep run log says backup=failed but not why: backup_qdrant prints the reason to stderr
Status: in-dev
Round: 0 / 3
Red commit: a53d975
Fix commit: f7d8d89
Contract frozen: 2026-12-13

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given an upkeep run whose backup step raises `QdrantBackupError` or `OSError`, when it ends, then `scheduled_index_upkeep_<stamp>.log` holds that error's text and the exit code is 1. | tests/unit/test_ops82_acceptance.py::test_ac1_* (real `_backup`, both error types and a multi-line message) | |
| AC2 | unit | Given `backup_qdrant.py` run by hand with a failing snapshot, when it exits, then stderr holds one `backup_qdrant: <error>` line and the exit code is 1, as today. | tests/unit/test_ops82_acceptance.py::test_ac2_* (in-process with capsys, and a fresh subprocess where logging.lastResort is not hidden by pytest) | |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops82_acceptance.py -q`

## Out of scope
- `backup_qdrant.py`'s hard-coded Qdrant URL, preflight and pruning.
- Telegram from the 01:30 upkeep.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-13 dev (from 950f11c; Shape A). Red a53d975, fix f7d8d89. Status stays in-dev: cross-vendor Interrogate is next. Nothing pushed; #646 not edited.
  - On unmodified 950f11c the red file gave `3 failed, 7 passed`. The 3 failures are the AC1 cases (QdrantBackupError, OSError, multi-line message: the run log lacks the reason). The 7 passes are the AC2 in-process and real-process cases (3 + 3, today's behaviour) and the out-of-scope guard.

### Design calls
- D1 (Shape A): `scripts/backup_qdrant.py` only. `main()`'s `except (QdrantBackupError, OSError)` builds `line = f"backup_qdrant: {_one_line(e)}"`, calls `logger.error("%s", line)` and then prints the same line to stderr. `run_scheduled_index_upkeep.py` is unchanged: its `open_job_log` file handler sits on the root logger, so the record reaches the run log.
- D2: the logger has a fixed name, `backup_qdrant` (`__name__` is `__main__` by hand and varies in tests), and carries a `NullHandler`. Without a handler anywhere in the hierarchy, a by-hand run (no logging configured) would echo the record through `logging.lastResort` and print the reason twice, breaking AC2. pytest's capture handlers hide that in-process, which is why AC2 also has a fresh-subprocess test.
- D3: the `NullHandler` is added only if the logger has none, so repeated exec of the file (the unit tests load it with `spec_from_file_location`) does not stack handlers.
- D4: the logged line is the one-line text, so a multi-line error stays one line in the run log and on stderr.
- Shape B (the upkeep redirecting stderr and replaying it) was rejected: it scrapes a human-facing string, swaps a process global, and leaves other callers without the reason.

### Known limits (for Interrogate and QA)
- Under the upkeep, stderr shows the reason twice (a timestamped basicConfig line and the bare print). Task Scheduler drops stderr; OPS-79 already accepts duplicate stderr inside a job.
- `--restore` failures go through the same `except` and are logged as well.

### Verification at f7d8d89
- `scripts/ticket.py verify OPS-82` and `tests/unit/test_ops82_acceptance.py`: `10 passed, 1 warning`, exit 0.
- Ten guard files (run_lock first: test_run_lock, test_ops82_acceptance, test_ops77_acceptance/regressions, test_ops78_acceptance/regressions, test_ops79_acceptance/regressions, test_ops71_acceptance, test_dbt92_acceptance): `313 passed` (303 baseline + 10), exit 0. Full `tests/unit` not run in this pass.
- Every test patches `QDRANT_URL`, `_http` and `snapshot`; no live Qdrant (:6333), Postgres, :8000, Docker or Telegram contact, and the main repo's `logs/` was not touched. No `.env` copied.

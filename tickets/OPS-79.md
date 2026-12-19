# OPS-79 (#642) -- Scheduled jobs fail silently: backup_db.py's docker calls have no timeout, the health check and index upkeep keep no run log, and the crawl reports Qdrant-down and ENOSPC only as a trailing clause
Status: qa-passed
Round: 1 / 3
Red commit: 092837a (amended once from 4c8a307, see Dev log)
Fix commit: f60cc70, 29a3e65 (Interrogate fixes)
Contract frozen: 2026-12-13

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a fake `run` that raises `subprocess.TimeoutExpired` on `docker ps`, `pg_dump` or `pg_restore --list` (one case each), when `backup_db.py` runs, then: every docker call got a finite `timeout`: 60 s for `docker ps`, and `DB_BACKUP_TIMEOUT_S` (default 1500) each for the dump and the verify, so all three fit inside the 1 h task limit; Telegram gets one `FAILED: TimeoutExpired` message and the exit code is 1; no `.partial` file is left and no dump is pruned. | tests/unit/test_ops79_acceptance.py::test_ac1_* (timeout on each call, TimeoutExpired on each, knob, bad values) | yes |
| AC2 | unit | Given `run_scheduled_health_check.py` and `run_scheduled_index_upkeep.py` with mocked steps and a temporary `SCHEDULE_LOG_DIR`, when each runs, then it writes `scheduled_health_check_<YYYY-MM-DD_HHMM>.log` or `scheduled_index_upkeep_<YYYY-MM-DD_HHMM>.log` with every line it logged: including the text of each message it handed to `send()`, its `dense=ok` or upkeep note line, and `notify_telegram`'s failure or queued lines; only the newest `SCHEDULE_LOG_KEEP` (28) logs per job are kept; a log dir that cannot be opened leaves the run on stderr with the same exit code; a unit run never writes to or prunes the real `logs/`. | tests/unit/test_ops79_acceptance.py::test_ac2_* (both jobs: texts, notify lines, keep, unopenable dir, detach, isolation, call-time env) | yes |
| AC3 | unit | Given a crawl whose index drain returns `Qdrant reconcile failed (<n> queued)`, or one of whose source details names errno 28 / `No space left on device`, when the crawl reports, then besides the unchanged summary line it sends one more message naming each cause (`Qdrant down: <n> queued`, `disk full: <sources>`). With neither, it sends only the summary line, as today. | tests/unit/test_ops79_acceptance.py::test_ac3_* (each cause, both, summary and exit code unchanged, neither, dry run) | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops79_acceptance.py tests/unit/test_backup_db.py tests/unit/test_ops77_acceptance.py tests/unit/test_run_scheduled_health_check.py tests/unit/test_run_scheduled_crawl.py -q`

## Out of scope
- `DB_BACKUP_MAX_AGE_HOURS` stays 48 h (OPS-23). Once a hung run alerts itself, the stale rule covers only a job that never fires, and a tighter limit would raise false alarms after a late `-StartWhenAvailable` start.
- Telegram from the 01:30 upkeep itself (OPS-77 keeps the 05:30 line as its alarm); the crawl's exit code; pg_dump retention (KEEP 14).
- Merging the three `open_run_log` copies; re-registering Task Scheduler jobs with output redirects.
- Host free-space alarms and `backup_qdrant.py` (OPS-78).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| F1 | 1 | FOLLOW-UP | -- | OPS-81 (#645): `crawl_newsdetails` swallows a per-batch ENOSPC (`crawler_service_impl.py:385-387`); the source ends `ok`, `saved=0`, and no source detail names the disk. | filed |
| F2 | 1 | FOLLOW-UP | -- | OPS-82 (#646): the upkeep run log says `backup=failed` and not why; `backup_qdrant.main` prints the reason to stderr (`backup_qdrant.py:338-340`). | filed |
| N1 | 1 | NIT | AC2 | No test isolates the standalone `dense=ok` and ADR-040 trigger log lines (both mutants survive: the summary message repeats them). A run that sends nothing logs both at HEAD. | noted |
| N2 | 1 | NIT | -- | No test asserts exit 0 for a Qdrant-only outage with every source ok (the mutant survives). HEAD exits 0. | noted |
| N3 | 1 | NIT | -- | The `winerror 112` marker and Windows' sentence are only tested in one string, so either can be dropped with tests green. Each matches alone at HEAD. | noted |
| N4 | 1 | NIT | -- | The "never prune the current log" guard has no observable effect on Windows, which refuses to delete an open file (the mutant survives). | noted |
| N5 | 1 | NIT | -- | `DB_BACKUP_TIMEOUT_S` above 1770 no longer fits the task's 1 h (accepted up to 86400; `OPERATIONS.md` says a larger value may not fit). | noted |
| N6 | 1 | NIT | -- | The 05:30 `check_crawlers.py` subprocess has no timeout (pre-existing, not observed to hang). | noted |

## QA round 1 (2026-12-13, audited 44e0f02) -- PASS
- Tamper: `git diff 092837a..HEAD -- tests/unit/test_ops79_acceptance.py` empty; `4c8a307 -> 092837a` is the recorded one-line `_load` fix. `notify_telegram.py`, `backup_qdrant.py`, `run_scheduled_extraction.py` and `crawler_service_impl.py` unchanged against `dev`. `DB_BACKUP_MAX_AGE_HOURS`, KEEP 14 and the crawl's exit line unchanged.
- `ticket.py verify OPS-79`: 239 passed, exit 0. Fifteen guard files with `test_backup_db.py`: 479 passed; with `test_notify_telegram.py` in its place (the dev's list): 502 passed. `pytest tests/unit`: 5741 passed, 6 skipped. No DB code or migration changed, so no integration run. `repo_rules.check_all`: empty; `OPERATIONS.md` doc-path violations 21 at HEAD and on `dev`, none new.
- Mutants (scratch `git archive`): 82 run, 76 red. Survivors: N1 (2), N2 (1), N3 (2), N4 (1); added assertions in the scratch copy turned the first five red and passed at HEAD.
- Fresh processes, dead DB and Qdrant ports, no Telegram token: the real health check's log holds every stderr line and all 4 queued message texts verbatim; a crash, an unopenable log dir, keep=3, and the upkeep's bad-argument, dead-DB and after-heavy-imports runs behave per AC2. A real worker child gave `disk full: ANTARA, CNBC, KOMPAS, TEMPO`; a real drain against a dead Qdrant gave `Qdrant down: 46135 queued`. A real child killed on timeout at each of the three calls: one `FAILED: TimeoutExpired`, exit 1, no `.partial`, nothing pruned.
- No real Docker, `pg_dump`, Telegram, `:6333` or `:8000` contact; main `logs/` has no job log of either kind and `backups/pg_dump` is unchanged. `#642` stays open: the branch is not merged.

## Dev log (newest first, 1-3 lines per session)
- 2026-12-13 dev: cross-vendor Interrogate of f60cc70 (Antigravity ctx_3989e2090836, Claude ctx_528fcdd87e41); F1-F7 fixed in 29a3e65, 20 regression cases in `tests/unit/test_ops79_regressions.py`. Handed to QA. Nothing pushed.
- 2026-12-13 dev (from 7d39ab1; Shape A). Red 092837a, fix f60cc70. Status stays in-dev: cross-vendor Interrogate is next. Nothing pushed; #642 not edited.
  - The red commit was amended once, before the fix commit, with the coordinator's approval: 4c8a307 -> 092837a. Reason: `_health()` loaded `scheduled_health_check.py` (the log prefix) instead of `run_scheduled_health_check.py`, so its tests were red on a FileNotFoundError. One line, no assertion changed.
  - On the amended commit's file over a `git archive` of 7d39ab1: `52 failed, 5 passed`, no FileNotFoundError. The 5 are the AC3 "no cause" (4) and dry-run (1) guards.

### Design calls
- D1: the Qdrant cause matches only the count form `^Qdrant reconcile failed (<n> queued)`. The count-less `Qdrant reconcile failed: <ExcType>` can be a Postgres failure and is what every crawl harness run returns. A count of 0 still fires.
- D2: disk-full markers in a source's detail, matched whatever the case: `errno 28`, `no space left on device`, `winerror 112`, `not enough space on the disk` (the last two are Windows' words), `diskfull`. One list, in `source_worker.py`; the crawl imports it. A marker that the 200/300 character cut would drop is appended to the detail as ` ... [<marker>]`; other details are cut as before. Every phase, any status; source names sorted, unique. A source that recovered on retry is not named. The store-check note and "FAILED to start" are not source details.
- D3: one extra message after the summary, causes joined by ` · `, Qdrant first. Summary text and exit code unchanged.
- D4: the health check logs `telegram: <full text>` before `send()`, so a hung or failed send leaves the text in the file.
- D5: the log stamp is naive local time (WIB on the host), as the crawl's. Two runs in one minute append to one file. Pruning sorts by filename.
- D6: one `SCHEDULE_LOG_KEEP` for both jobs, each keeping its own newest. A bad value warns and counts as 28; a bad `DB_BACKUP_TIMEOUT_S`, or one above 86400, warns and counts as 1500, so `import backup_db` never raises (the health check's stale-dump alarm needs it).

### Known limits (for Interrogate and QA)
- On timeout `subprocess.run` kills `docker.exe`; the `pg_dump` inside the container may keep running.
- An exception that escapes either job now goes to the run log with its traceback and still propagates (F2), so stderr shows the traceback twice. A command-line syntax error exits 2 before a log is opened.

### Verification at f60cc70
- `git diff 092837a..HEAD -- tests/unit/test_ops79_acceptance.py`: empty.
- `git diff dev..HEAD -- scripts/notify_telegram.py scripts/backup_qdrant.py newscrawler/tools/disk_space.py`: empty.
- `scripts/ticket.py verify OPS-79`: `239 passed, 2 warnings`, exit 0.
- The fourteen guard and hygiene files (run_lock first; ops71 and dbt92 run `repo_rules.check_all`): `482 passed, 10 warnings`, exit 0.
- `pytest tests/unit` with `QDRANT_URL=http://127.0.0.1:1`: `5721 passed, 6 skipped, 27 warnings` (837 s), exit 0.
- Real upkeep process with a bad argument (exits before any database or Qdrant call): the lines are in the run log and on stderr, exit 2; with a regular file as `SCHEDULE_LOG_DIR`, a "could not be opened" warning and the same exit 2.
- `<main repo>/logs` holds no `scheduled_health_check_*` or `scheduled_index_upkeep_*` file, before or after. No `.env` copied; no prod database, `:6333` or `:8000` contact.

### Interrogate on f60cc70 and what 29a3e65 changed
Two cross-vendor passes, Antigravity (`dispatch:ctx_3989e2090836`) and Claude (`dispatch:ctx_528fcdd87e41`), each verified the 482-test baseline clean; they converged on seven actionable findings.
1. F1 (HIGH): the markers were case-sensitive, and the 200/300 character cut could drop them (a 256-character `faiss::write_index` error, a long SQLAlchemy `DiskFull`). Fixed as in D2.
2. F2 (MED): an exception escaping either job's `main()` was not in its run log. Both now log `... crashed` with the traceback and re-raise.
3. F3 (LOW): `SCHEDULE_LOG_DIR="   "` was used as a path (WinError 3). A blank value is unset.
4. F4 (LOW): `close_job_log` let an `OSError` from `handler.close()` (full disk) replace the job's exit. It detaches, then ignores that error.
5. F5 (LOW): the crawl's extra message was not in `scheduled_crawl_*.log`. It is logged as `ALERT: ...` before it is sent.
6. F6 (LOW): a huge finite `DB_BACKUP_TIMEOUT_S` overflows on Windows. Accepted range is above 0 to 86400.
7. F7 (LOW, docs): `OPERATIONS.md` now says an `argparse` error exits 2 before the upkeep's log is opened.

Fail-on-old proof: `tests/unit/test_ops79_regressions.py` over a `git archive` of 58f0018: `16 failed, 4 passed`. The 4 are guards that hold on both (three "other details are cut as before", one "86400 is still accepted"). On 29a3e65 all 20 pass.

### Out-of-scope follow-ups (not changed)
- `newscrawler/domain/services/crawler_service_impl.py:385-387` swallows a per-batch ENOSPC, so that source's detail never names it (Claude F3).
- `scripts/backup_qdrant.py:337-339` prints its failure to stderr instead of logging it, so the upkeep's run log lacks it (Claude F7).

### Verification at 29a3e65 (`QDRANT_URL=http://127.0.0.1:1`, run one after another)
- `git diff 092837a..HEAD -- tests/unit/test_ops79_acceptance.py`: empty.
- `git diff dev..HEAD -- scripts/notify_telegram.py scripts/backup_qdrant.py newscrawler/tools/disk_space.py newscrawler/domain/services/crawler_service_impl.py`: empty.
- `scripts/ticket.py verify OPS-79`: `239 passed, 2 warnings`, exit 0.
- Guard and hygiene suite, fifteen files (run_lock first): `502 passed, 10 warnings`, exit 0.
- `pytest -p no:cacheprovider tests/unit`: `5741 passed, 6 skipped, 27 warnings` (780 s), exit 0.
- `<main repo>/logs` holds no `scheduled_health_check_*` or `scheduled_index_upkeep_*` file; the `backups/pg_dump` listing is the same before and after the runs.

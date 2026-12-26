# OPS-77 (#635) -- ADR-040: nightly index upkeep -- bounded queue sweep, Postgres-vs-Qdrant check, daily Qdrant snapshots, and dense + 26 h queue-age alarm on the health line
Status: qa-passed (round 1, 2026-12-15; #635 stays open until the owner approves the ledger landing and close)
Round: 1 / 3
Red commit: f9f2ea8
Fix commit: 1ce5de6
Red-test fix commit: 1eb6946 (two AC1 age checks; see Dev log)
Interrogate fix commit: ad6c709 (F1-F3; tests/unit/test_ops77_regressions.py)
Contract frozen: 2026-12-09

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a 1,000-row backlog and a time budget that lets 2 batches finish, when `reconcile_index.py --max-minutes` or the crawl's end-of-run drain (`INDEX_DRAIN_MAX_MINUTES`) runs, then: exactly 2 batches are reconciled and acknowledged, and the rest stay queued; `remaining` and the oldest age are printed, or noted for the crawl; the exit code is `0`. | tests/unit/test_ops77_acceptance.py::test_ac1_* (reconcile max_seconds/clock, reconcile_index.py --max-minutes, crawl drain note, non-positive budget exit 2) | yes |
| AC2 | unit | Given Postgres chunks and a fake Qdrant with one missing point, one extra point and one payload mismatch per level, when `check_store_consistency.py` runs its Qdrant section, then: it prints per level `live_chunks`, `qdrant_count`, `missing`, `extra` and `payload_mismatch` (`sitemap_id`, `posted_at`, `topic`, `source`), plus the queue size and oldest age; it exits `1`, and `0` when every count is `0`; it calls no port write and passes `test_vector_writer_guard.py`. | tests/unit/test_ops77_acceptance.py::test_ac2_* (drift exit 1, clean exit 0, queued-diff exclusion, streamed merge-join, Qdrant unavailable, --json report, writer guard) | yes |
| AC3 | unit | Given the daily health run, when any of these holds, then the Telegram message is sent and names each cause; with all four clean, it carries one `dense=ok queue=<n> oldest=<h>h` line: the oldest `enqueued_at` is older than `26 h`; `health()` is not `ok`; `backup_qdrant.py --check` fails; the last nightly consistency counts are not `0`. | tests/unit/test_ops77_acceptance.py::test_ac3_* (each cause alone, all four in one message, young queue, dense=ok printed/logged/next to trigger line, never raises) | yes |
| AC4 | unit | Given `scripts/run_scheduled_index_upkeep.py` with mocked steps, when it runs, then: it waits for and takes `.scheduled_crawl.lock` (`--wait-for-crawl`, as the 21:00 extraction does); it runs the bounded sweep, the consistency check and `backup_qdrant.py`, in that order; it writes one `crawl_log` row with their counts, and exits non-zero when a step fails. | tests/unit/test_ops77_acceptance.py::test_ac4_* (wait then lock held per step, order, backup after check failure/drift, one crawl_log row, exit 1/2) | yes |
| AC5 | run: 3 | After the nightly task is registered, each of three consecutive nights shows: the queue at `0` after the sweep; `0` count and `0` payload mismatches on both levels; a new snapshot per collection in `backups/qdrant/`, with the newest 7 kept; `dense=ok` on the next morning's health line. | 3 nights after the owner registers the 01:30 WIB task: crawl_log task='index_upkeep' notes, backups/qdrant/, 05:30 dense=ok line | yes (12-13, 12-14, 12-15 01:30 WIB clean: crawl_log 10398, 10543, 10688; 05:30 `dense=ok` read from the run logs 12-14 and 12-15, reconstructed for 12-13) |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops77_acceptance.py -q`

## Out of scope
- The read cutover and `/api/health`'s `dense` field (SYS-303); stopping the FAISS writes and removing the FAISS half of `check_store_consistency.py` (SYS-304);
- The outage and restore drills, and deleting `NEWS_L1/`/`NEWS_L2/` (SYS-305);
- Changing the queue triggers, embedding throughput or the ONNX encoder; repairing mismatches automatically (the sweep plus `repair_store_consistency.py` by hand).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 0 (held) | NIT | - | Mutant `LevelDiff.drift = missing + extra` (payload ignored) survives all 62 OPS-77 tests: no test has payload-only drift reach the `--qdrant` exit code or the job's `clean` flag. HEAD is right (`drift` = 1 for one topic mismatch). | noted |
| N2 | 0 (held) | NIT | - | Mutant `if upkeep["status"] != "completed"` -> `if False` survives: the `index_upkeep failed` case uses note `sweep=ok`, which trips the unparseable branch instead. HEAD is right: a `failed` row whose counts are all 0 (`backup=failed`) is still named a cause. | noted |
| N3 | 0 (held) | NIT | - | Dev's candidate follow-up, a stale `completed` `index_upkeep` row still reading clean: the window is bounded, because this job takes the daily snapshots, so a task that stops firing trips the `backup_qdrant.py --check` cause after 48 h, and the 26 h queue-age cause once rows wait. Not filed (no AC; bounded by an existing cause). | noted |

## QA log (newest first)
- 2026-12-15 QA (independent; audited dev c15a5cd, the code the scheduled tasks run; ledger branch at 3b1ea57) -- round 1: VERDICT: PASS.
  - AC5, all read-only (times WIB; crawl_log stores UTC):

    | Night 01:30 | log_id | status | remaining | l1 live = qdrant | l2 live = qdrant | missing/extra/payload, both levels | new snapshot pair (UTC stamp) | next 05:30 line |
    |---|---|---|---|---|---|---|---|---|
    | 12-13 | 10398 | completed (swept 63172) | 0 | 355565 | 2544423 | 0/0/0 | 20261212T1856/1857 | not persisted; reconstructed (below) |
    | 12-14 | 10543 | completed | 0 | 358222 | 2563211 | 0/0/0 | 20261213T1831/1832 | `dense=ok queue=0 oldest=0h` (05:30:06) |
    | 12-15 | 10688 | completed | 0 | 362683 | 2594011 | 0/0/0 | 20261214T1832 | `dense=ok queue=0 oldest=0h` (05:30:07) |

  - 12-13's line: run logs for the health check start 12-14 (OPS-79). `upkeep_causes` run on rows 10398/10543/10688 returns `[]`; the other causes rest on the 12-13 round's record above (queue drained 01:58, snapshots 3.5 h old, Qdrant answering 200 at 05:30). The Qdrant container was recreated 12-13 17:04 WIB, so its log for that morning cannot be re-read.
  - 05:30 health task result on 12-15 is exit 1 from `check_crawlers.py` (4 BROKEN outlets), not a dense cause.
  - Task Scheduler `NewsAggregator Index Upkeep`: LastRunTime 12-15 01:30:01, LastTaskResult 0, NextRunTime 12-16 01:30, NumberOfMissedRuns 0; events 107/129/100/200 at 01:30:01, 201 "return code 0" and 102 at 01:33:39. Queue at 06:0x WIB: 0 rows.
  - Snapshots: 6 per collection in `backups/qdrant/` (12-09 manual, then 12-10, 11, 13, 14, 15; none for the failed 12-12), so production has not pruned yet. `backup_qdrant.prune(KEEP=7)` run on 9 dummy files per collection left the newest 7. `backup_qdrant.py --check` exit 0.
  - Checks on a detached copy of c15a5cd: acceptance file 38 passed (also `ticket.py verify OPS-77` there, exit 0); acceptance + regressions + writer guard 65 passed; `tests/unit` 5856 passed, 6 skipped, 4 failed in `test_ops70_acceptance.py` for the missing `venv\` in the copy (7/7 pass with the junction); `tests/integration` with `test_sys292_qdrant_adapter.py` deselected (it writes to :6333) and `QDRANT_URL` at port 1: 773 passed, 1 skipped; `repo_rules` exit 0. On the branch tip: `ticket.py verify OPS-77` 38 passed, `repo_rules.check_all('.')` `[]`.
  - Mutants on c15a5cd (git-archive copy, acceptance + regressions): 34/36 killed (one, "ack without delete", by the pytest timeout). Survivors are exactly N1 and N2.
  - Tamper (rule 10): `git diff f9f2ea8..c15a5cd` on the acceptance test is 3 added / 3 removed, the recorded 1eb6946 fix; nothing since. Out of scope: the OPS-77 diff (f9f2ea8..af0f211) has no web, migration or `/api/health` change and no secret.
  - Qdrant log since 12-15 06:00 WIB shows no write request from these runs. No production database or Qdrant write; the web server on :8000 untouched.
  - Blockers: none. Follow-ups: none. NITs: N1-N3 unchanged.
- 2026-12-14 QA (independent; code on dev 0c3b5e3) -- VERDICT: HELD (AC5). Round not consumed (qa-rules 12). Run on request, one day before the Held-until date.
  - AC5 night 2 of the restarted streak, 12-14 01:30 WIB (log 10543): completed in 3 min. `sweep=ok swept=0 batches=0 remaining=0 oldest_h=0.0 stopped=drained check=done l1 358222/358222 l2 2563211/2563211`, missing/extra/payload 0 on both levels, `l1_queued=0 l2_queued=0`, `backup=ok`. New snapshot pair `news_l1_20261213T183156Z` / `news_l2_20261213T183235Z`; 10 files in `backups/qdrant/`, so nothing was pruned (at most 7 per collection are kept). Task Scheduler: LastRunTime 12/14 01:30:01, LastTaskResult 0, NextRunTime 12/15 01:30:00.
  - Streak: 12-13 clean (night 1), 12-14 clean (night 2). Night 3 is 12-15 01:30 WIB, plus the 12-15 05:30 `dense=ok` line, which goes only to stdout and Telegram, so it cannot be read back from the DB. Held until 2026-12-15 is unchanged.
  - OPS-78/79 changed two OPS-77 files on dev since af0f211 (`scripts/run_scheduled_health_check.py`, `scripts/run_scheduled_index_upkeep.py`), so AC1-AC4 were re-checked on dev: `ticket.py verify OPS-77` 38 passed; the OPS-77 acceptance + regressions, vector_writer_guard, run_scheduled_health_check, check_store_consistency and crawl_log_orphans suites 141 passed; `repo_rules` exit 0. Tamper diff `f9f2ea8..dev` on the acceptance test is still only the 3 approved lines of 1eb6946 (3 removed, 3 added). Full tests/unit and mutants were not re-run: a HELD round consumes nothing and the final round will do them.
  - Blockers: none. Follow-ups: none. NITs: N1-N3 unchanged.
- 2026-12-13 QA (independent; audited branch tip af0f211, code identical to dev b5f7673) -- VERDICT: HELD (AC5). Round not consumed (qa-rules 12).
  - AC5 evidence. Sources, all read-only: prod `crawl_log` (task='index_upkeep', SELECT in a read-only session; times stored in UTC, 18:30 UTC = 01:30 WIB next day); `backups/qdrant/`; Task Scheduler; `docker inspect`/`docker logs` of `newsaggregator-qdrant`.

    | Night (01:30 WIB) | log_id | status | queue after sweep | l1 live/qdrant, missing/extra/payload | l2 live/qdrant, missing/extra/payload | new snapshot per collection | next 05:30 dense line | Night |
    |---|---|---|---|---|---|---|---|---|
    | 12-10 | 9966 | completed (18:30:03-18:33:44 UTC) | remaining=0 | 342195/342195, 0/0/0 | 2447307/2447307, 0/0/0 | news_l1_20261209T183147Z (877,847,040 B), news_l2_20261209T183243Z (6,290,494,464 B) | not recorded (stdout + Telegram only) | clean |
    | 12-11 | 10110 | completed (18:30:04-18:33:45 UTC) | remaining=0 | 347711/347711, 0/0/0 | 2487451/2487451, 0/0/0 | news_l1_20261210T183158Z (904,481,280 B), news_l2_20261210T183246Z (6,372,055,552 B) | not recorded (stdout + Telegram only) | clean |
    | 12-12 | 10254 | **failed** after 6 s | remaining=33402, oldest_h=18.1 | check=failed | check=failed | none (backup=failed) | dense alarm (failed row is a cause) | **failed** (Qdrant down) |
    | 12-13 | 10398 | completed (18:30:04-18:58:14 UTC), article_count 63172 | swept=63172 batches=247 remaining=0 stopped=drained | 355565/355565, 0/0/0 | 2544423/2544423, 0/0/0 | news_l1_20261212T185627Z (938,259,968 B), news_l2_20261212T185713Z (6,527,816,192 B) | reconstructed ok (below) | clean |

  - Verbatim 12-13 note (log 10398): `sweep=ok swept=63172 batches=247 remaining=0 oldest_h=0.0 stopped=drained check=done l1_live=355565 l1_qdrant=355565 l1_missing=0 l1_extra=0 l1_payload=0 l1_queued=0 l2_live=2544423 l2_qdrant=2544423 l2_missing=0 l2_extra=0 l2_payload=0 l2_queued=0 backup=ok`. The 63,172-row backlog left by the outage drained in one bounded run (28 min, within `--max-minutes 120`).
  - Verbatim 12-12 note (log 10254): `sweep=error swept=0 batches=0 remaining=33402 oldest_h=18.1 stopped=error check=failed backup=failed`.
  - `backups/qdrant/` now holds 4 snapshots per collection, the 12-09 10:38 WIB manual pair plus one per clean night (none for 12-12). At most 7 are kept, so nothing has been pruned yet.
  - Task Scheduler: `Get-ScheduledTaskInfo '\NewsAggregator Index Upkeep'` gives LastRunTime 13/12/2026 01:30:01, LastTaskResult 0, NextRunTime 14/12/2026 01:30:00, NumberOfMissedRuns 0. The Operational log for 12-13 shows event 107 (time trigger), 100/129/200 at 01:30:01 (pid 110820), and 201 "return code 0"/102 at 01:58:19. Earlier events have rolled out of the log.
  - 05:30 health line: `run_scheduled_health_check.py` only prints and logs `dense=ok` to stdout (not captured) and sends it with the crawler message on Telegram, so no file or crawl_log row records it. The 12-13 05:30 run's LastTaskResult 1 is `check_crawlers.py`'s exit code (unhealthy outlets), not the dense status. Each `dense_status` cause was absent at 05:30 12-13, which reconstructs `dense=ok`:
    - the latest upkeep row (10398) is completed with all DRIFT_KEYS 0;
    - the newest snapshots were about 3.5 h old;
    - the queue was drained to 0 at 01:58, so no row could be 26 h old by 05:30;
    - `newsaggregator-qdrant` started 2026-12-12T15:57:09Z (22:57 WIB) with 0 restarts and is healthy. Its log shows the health check's `GET /collections/news_l1|news_l2[/exists]` at 22:30:07 UTC, all 200.
    - This is a reconstruction, not the line itself.
  - AC5 verdict: the 12-12 failure breaks both 3-night windows (12-10..12-12 and 12-11..12-13), so AC5 cannot pass today. The cause is the 12-11/12-12 Qdrant outage, which the 12-12 round already classified as an ops incident; the code reported it as AC3/AC4 require.
    - Not BLOCKED: there is no failing reproduction against the code (rule 3).
    - HELD: the streak restarted with 12-13 as night 1. Nights 2 and 3 are 12-14 and 12-15 01:30 WIB, plus the 12-15 05:30 line.
  - Checks at af0f211, one after another: `ticket.py verify OPS-77` 38 passed (exit 0); `python -m newscrawler.tools.repo_rules` exit 0, empty output. Tamper: `git diff f9f2ea8..HEAD -- tests/unit/test_ops77_acceptance.py` is still exactly the 3 lines of 1eb6946. Full suites were not re-run: there is no code change since the landing run on dev b5f7673.
  - Ledger: dev's 12-12 round (c180851) was not on this branch, so it was cherry-picked here first (75bf8d9) to keep one ledger history.
  - Blockers: none. Follow-ups: none. NITs: N1-N3 unchanged.
- 2026-12-12 QA (independent; HEAD b5f7673 + af0f211) -- VERDICT: HELD (AC5). Round not consumed (qa-rules 12).
  - AC5 evidence, read-only from prod crawl_log (task='index_upkeep'), `backups/qdrant/` and Task Scheduler:
    - Night 1, 12-10 01:30 WIB (log 9966): completed. `sweep=ok remaining=0`; l1 347711/347711 and l2 2487451/2487451 (live/qdrant); missing, extra, payload all 0; `backup=ok`. Snapshots `news_l1_20261209T183147Z`, `news_l2_20261209T183243Z`.
    - Night 2, 12-11 01:30 WIB (log 10110): completed. `sweep=ok remaining=0`; l1 347711, l2 2487451; all 0; `backup=ok`. Snapshots `news_l1_20261210T183158Z`, `news_l2_20261210T183246Z`.
    - Night 3, 12-12 01:30 WIB (log 10254): **failed**, 6 s run, task result 1. `sweep=error swept=0 batches=0 remaining=33402 oldest_h=18.1 stopped=error check=failed backup=failed`. No snapshot written.
  - Cause is the environment, not the code: Qdrant has refused connections (WinError 10061) since 2026-12-11 07:22 WIB, in the 12-11 07:00 crawl's drain, and every later drain and sweep. Port 6333 refuses; `docker ps` returns nothing within 40 s, though Docker Desktop and WSL processes are up. The queue was 46,135 rows at 17:00 on 12-12, oldest enqueued 12-11 07:21 WIB.
  - The code behaved as AC3/AC4 require when a step fails: exit non-zero, one `failed` crawl_log row naming each step (including `stopped=error`, F3), rows kept queued, and the 05:30 health check also exited 1. This is a live confirmation of the failure path, not a defect. No blocker: there is no failing reproduction citing an AC.
  - AC5 needs three consecutive clean nights, so the streak restarts after Qdrant is restored: the queue drains to 0 and a new night passes the check. Per night, check crawl_log notes (queue 0, l1/l2 missing/extra/payload 0), a new snapshot per collection with the newest 7 kept, and the next 05:30 `dense=ok` line. The 05:30 health lines of 12-10 and 12-11 were not verified (Telegram only).
  - AC1-AC4 are unchanged from the 12-09 round (PASS; no code change since: `git diff 38e94bd..HEAD --stat` is the merge only). Suites were not re-run: HELD does not consume a round and nothing in the tree changed.
  - Blockers: none. Follow-ups: none (an outage of a dependency is an ops incident; the job and alarm reported it). NITs: N1-N3 unchanged.
- 2026-12-09 QA (independent; audited HEAD 38e94bd) -- VERDICT: HELD (AC5). Round not consumed (qa-rules 12).
  - Preconditions: #635 OPEN with `status: ready-for-qa`; ledger in-qa, Round 0 / 3, red f9f2ea8; tree clean at 38e94bd.
  - Tamper (rule 10): `git diff f9f2ea8..HEAD -- tests/unit/test_ops77_acceptance.py` changes exactly the 3 lines of 1eb6946, which the Dev log records:
    - `_backlog` t0 now reads `datetime.now(timezone.utc)` instead of the import-time `NOW`;
    - the reconcile_index age bound goes from `29.9 < age < 30.5` to `29.5 < age < 30.2`;
    - the crawl-note regex goes from `30(\.\d+)?` to `(29\.[89]|30\.0)\d*`.
    - No assertion is removed and no AC bar is weakened. Both bounds still pin the true 29.86 h; the upper bound is tighter.
  - Other test diffs, `dev..HEAD`: only additions. There is a `_dense_clean` autouse fixture in test_run_scheduled_health_check.py, plus one `_dense_status` patch in test_crawl_log_orphans.py. No existing assertion changed.
  - Scope: no migration, no web or `/api/health` change, no FAISS-write change, no trigger change. Out of scope is respected.
  - Checks, run one after another:
    - `ticket.py verify OPS-77`: 38 passed, exit 0.
    - The 13 named suites: 326 passed, exit 0.
    - `python -m newscrawler.tools.repo_rules`: exit 0, empty output.
    - `verify-index-queue check.py --mutants`: RESULT: OK. NoGhostPoints, NoMissingPoints and PayloadMatches pass at 1,175,344 states; the backfill model passes at 322,072; 11/11 mutants caught. SingleReconciler lists `scripts/run_scheduled_index_upkeep.py` as a locked caller.
    - `tests/unit`: 5498 passed, 6 skipped (643 s).
    - `tests/integration` (newsaggregator_test, port 5431): 294 passed, 1 skipped.
    - Read-only smoke of the new SQL (LIVE_PAGE_SQL, queue_stats, latest_upkeep, `= ANY`) on newsaggregator_test: all run.
  - Mutation run: 45 mutants in a git-archive scratch copy under %TEMP%, removed afterwards, each against test_ops77_acceptance.py + test_ops77_regressions.py. **43/45 killed.**
    - AC1, 11/11: deadline check removed; deadline check moved after the batch; budget_exhausted not cleared at remaining=0; reconcile() accepts non-finite max_seconds; `--max-minutes` not wired; reconcile_index accepts nan/inf; `stopped=budget` not printed; the crawl drain ignores INDEX_DRAIN_MAX_MINUTES; the non-finite fallback removed; the crawl remaining note dropped; the upkeep job accepts nan/inf.
    - AC2, 11/12: each of sitemap_id/posted_at/topic/source dropped (4); missing not counted; extra not counted; terminal-chunk exclusion removed; queued-diff exclusion removed; exit 0 on drift; queue/oldest line dropped; live_chunks not counted. **Survived:** drift ignores payload (N1).
    - AC3, 10/11: each trigger removed (>26 h queue age, health() not ok, backup --check, missing row, drift, unparseable note); dense=ok format changed; dense line not carried in the crawler message; causes never sent; format_note `stopped=error` dropped. **Survived:** a failed row reads clean (N2).
    - AC4, 11/11: lock not taken; no wait for the crawl; check before sweep; backup skipped on check failure/drift; two crawl_log rows; exit 0 on a step failure; sweep budget not passed; backup failure counted clean; sweep error counted clean; drift counted clean; article_count not the swept count.
    - Both survivors are test gaps. HEAD behaves correctly in each (probe output in N1/N2), so neither is a blocker (no failing reproduction).
  - Per AC:
    - AC1-AC4 PASS: each test was run and each fixed behaviour guarded by a killed mutant, apart from N1/N2.
    - AC5 HELD: the 01:30 WIB task is not registered, and the branch is unmerged and unpushed. It needs the owner's go to land and register it, then 3 consecutive nights. Check each night: crawl_log `task='index_upkeep'` notes (queue 0, l1/l2 missing/extra/payload 0), the `backups/qdrant/` snapshots (new one per collection, newest 7 kept), and the 05:30 `dense=ok` line.
  - Blockers: none. Follow-ups: none. NITs: N1-N3.

## Dev log (newest first, 1-3 lines per session)
- 2026-12-09 (Interrogate F1-F3 -> fixed in ad6c709; Claude pass F1, Antigravity pass F1-F3):
  - F1, non-finite budgets and waits:
    - `reconcile_index.py --max-minutes` and `run_scheduled_index_upkeep.py --wait-for-crawl` / `--max-minutes` now exit 2 on `nan`/`inf`. Before, they passed `<= 0`; in the job, `nan` with the lock held would have polled forever.
    - `IndexReconciler.reconcile` raises `ValueError` on a non-finite `max_seconds` before touching the queue.
    - The crawl drain uses the 15 min default when `INDEX_DRAIN_MAX_MINUTES` is not finite. Before, `nan` failed `> 0` and the drain ran unbounded. `0` or less is still unbounded, as documented.
  - F2: `budget_exhausted` is now set only while rows remain. Before, a queue that emptied right at the deadline, or one slow batch that drained it, reported `stopped=budget` with `remaining=0`. The deadline check stays at the top of the loop, before the fetch.
  - F3: `format_note` writes `stopped=error` when the sweep errored. Before, it wrote `stopped=drained` with rows left.
  - Repro: a bounded script (fakes only, lock wait mocked) shows each finding before (6adedc4) and fixed after (ad6c709): F1a rc 0 -> 2; F1b reached the wait -> rc 2 before the wait; F1c unbounded drain -> ValueError; F1d max_seconds None/inf -> 900.0; F2 budget_exhausted True -> False at remaining=0; F3 stopped=drained -> error. The Interrogate script under `run-GgyAKN` was not on disk.
  - `tests/unit/test_ops77_regressions.py`: 24 tests, of which 17 fail on 6adedc4 code (git-archive scratch copy) and all pass at ad6c709. The 7 that already passed guard behaviour that was already right: `-inf` on the CLI, a zero budget, a non-positive crawl budget being unbounded, and the budget/drained notes.
  - `tests/unit/test_ops77_acceptance.py` is unchanged; `git diff f9f2ea8..HEAD` on it is still only the 3 approved lines of 1eb6946.
  - Warning: `<unknown>:2: invalid escape sequence \S` comes from the pre-existing `scripts/check_entity_central_parity.py` (SYS-259, non-raw docstring), which `repo_rules` parses. `run_scheduled_index_upkeep.py` already had a raw docstring, so nothing changed in OPS-77's files.
  - Verification at ad6c709, run one after another:
    - `ticket.py verify OPS-77`: 38 passed.
    - The 13 named suites (acceptance, regressions, vector_writer_guard, run_lock, ops71, ops69, sys293, sys301, health_check, scheduled_crawl, check_store_consistency, ops67, crawl_log_orphans): 326 passed.
    - `repo_rules`: exit 0, empty output.
    - `check.py --mutants`: RESULT OK. The 3 invariants pass at 1,175,344 states; the backfill model at 322,072; 11/11 mutants caught.
    - tests/unit: 5498 passed, 6 skipped (584 s).
  - Candidate follow-up, not in any AC: a stale `completed` `index_upkeep` row from days ago still reads clean, so a nightly task that stops firing keeps `dense=ok` on the 05:30 line.
  - AC5 waits for the owner to register the 01:30 WIB task (`--wait-for-crawl 90 --max-minutes 120`, 3 h limit). QA can then hold it under qa-rules rule 12.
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

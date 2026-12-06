# OPS-65 (#595) -- Record web + crawler peak memory during the 07:00 crawl and print the ADR-040 trigger on the health line
Status: in-qa (HELD AC3, AC4 -- 2026-12-06)
Held until: 2026-12-07 (AC3: the 12-06/12-07 07:00 crawl_memory rows; AC4: a re-run right after a 07:00 crawl)
Round: 0 / 3 (round-1 review done 2026-12-06; HELD, round not consumed per rule 12)
Red commit: ac6866c
Contract frozen: 2026-12-05

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a sampler fed fake process tables (the crawl worker, a `uvicorn newscrawler.web.app` process, other processes), when it samples 3 times, then it reports the peak of (crawl + web) private commit and the per-process peaks, ignoring other processes and tolerating a process that exits mid-run. | `tests/unit/test_ops65_acceptance.py::test_ac1_peak_memory_sampler_tracks_combined_and_per_process_peaks_and_tolerates_exit` (passed). QA 12-06: passes at HEAD; mutants M1 (other procs counted as web), M2 (NoSuchProcess not caught), M3 (peak total = sum of per-process peaks), M8 (crawl pid ignored) all red; M4 (web peak = last sample) survives (N1). Live: `live_process_table` finds the uvicorn shim+child (pids 22916/34580, 13.76 GB private) | yes |
| AC2 | unit | Given a recorded peak of `26.0 GB` against a `25.1 GB` trigger, when the health-check line is built, then it reads `ADR-040 trigger: MET (peak 26.0 / 25.1 GB)`; at `20.0 GB` it reads `not met`; with no run recorded it reads `no data`. | `tests/unit/test_ops65_acceptance.py::test_ac2_adr040_trigger_health_line` (passed). QA 12-06: mutants M5 (`>=` at boundary), M6 (no-data text), M7 (health check never prints) all red. Live `_adr040_trigger_line()` on prod -> `ADR-040 trigger: no data` (0 `crawl_memory` rows); `record_crawl_memory` -> `latest_crawl_peak_gb` round-trip on `newsaggregator_test` -> `ADR-040 trigger: MET (peak 26.0 / 25.1 GB)` (rows deleted after) | yes |
| AC3 | run: 2 | The next 2 scheduled 07:00 crawls each write the sampled peak (every 30 s) into their `crawl_log` note, and the following health check prints the AC2 line. | Awaits the next 2 scheduled 07:00 WIB crawls (`crawl_log` task=`crawl_memory`) and following 05:30 health checks. QA 12-06 05:54: implementation landed 12-06 00:16, so no 07:00 run has used it yet; runs 1-2 = 12-06 and 12-07 07:00, health checks 12-07 and 12-08 05:30. Scheduled task passes no `--website`, so the sampler is armed. HELD | no |
| AC4 | live: `venv\Scripts\python.exe scripts/experiments/time_first_query_after_crawl.py` | Given the web process running and a 07:00 crawl just finished, when 5 frozen questions are each retrieved twice, then the script prints first-call and second-call ms per question and the web process's working set before and after (recorded in EXPERIMENTS, not gated: the page-in question). | Ran against `http://127.0.0.1:8000`: working set `10429.2 MB -> 10432.2 MB` (`+3.0 MB`), private commit `13.769 GB -> 13.772 GB`, first median `3639.9 ms` (`max=5776.3 ms`), second median `705.5 ms` (`max=996.9 ms`); exit 0; logged in `EXPERIMENTS.md`. QA 12-06: that run was at ~00:15, after the 19:00 crawl, so the Given "a 07:00 crawl just finished" was not met (the EXPERIMENTS entry itself says to re-run after a 07:00 crawl). QA re-ran the script at 06:00 (no crawl): mechanics OK (BEFORE 7999.2 MB / 13.761 GB private, first median 3907.0 ms, second median 852.7 ms, AFTER 8012.3 MB, exit 0). HELD for a run right after the 12-06 07:00 crawl, logged in EXPERIMENTS | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops65_acceptance.py -q`

## Out of scope
- any Qdrant work (ADR-040 Phases 1–2, filed after the trigger);
- changing memory use;
- the 19:00 crawl, the newsletter and the nightly (07:00 only);
- SYS-41's index bytes and load-time line.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | AC1 | mutant M4 (`self._peak_web = web_bytes`, last sample instead of peak) passes: the web fixture rises 16->17->18 GB, so per-process peak is only guarded for the crawl pid; code is correct | noted |
| N2 | 1 | NIT | -- | `run_scheduled_crawl.py` `finally`: `sampler.stop()` runs before `worker.close()`; an exception from `stop()` would skip the close. No reproduction (`live_process_table` swallows per-process psutil errors) | noted |

Checks 2026-12-06: Verify 2 passed; `tests/unit` 5132 passed, 6 skipped; `tests/integration` 283 passed, 1 skipped; `git diff ac6866c..HEAD -- tests/unit/test_ops65_acceptance.py` empty. Out of scope: diff touches no Qdrant, no memory use, sampling gated to 06:00-11:59 and full-list runs (19:00/nightly excluded), no SYS-41 lines -- clean.

QA check 2026-12-06 11:0x: Verify 2 passed; `tests/unit` 5139 passed, 6 skipped (queue run at 1fbf572); red tests unchanged since `ac6866c`. AC3 run 1 of 2 holds: `crawl_log` 9476 `crawl_memory` `completed` 00:00:12-01:18:16 UTC (the 12-06 07:00 crawl), note `peak_total_gb=36.24 peak_crawl_gb=22.46 peak_web_gb=13.78 samples=147` (147 samples in 78 min, about 32 s apart); the crawl log's SUMMARY line carries it. `_adr040_trigger_line()` now reads `ADR-040 trigger: MET (peak 36.2 / 25.1 GB)` (read-only, not the scheduled health check). Waits on the 12-07 07:00 crawl and the 12-07/12-08 05:30 health checks. AC4: still not run right after a 07:00 crawl (the 12-06 crawl ended 08:18 WIB; the SYS-285 prod rollout and QA's FAISS replays ran since), so UNVERIFIED; re-run straight after the 12-07 07:00 crawl. HELD (AC3, AC4).

QA setup 2026-12-06 15:5x (owner OK): QA-owned runner `scripts/experiments/qa_2026-12-06/run_ops65_ac4_after_crawl.py`, one-off task "NewsAggregator QA OPS-65 AC4" at 2026-12-07 06:55. It waits for `.scheduled_crawl.lock` to be taken then cleared, logs whether the web process predates the crawl and the run's `crawl_memory` row, then runs `time_first_query_after_crawl.py` once; output in `logs/qa_ops65_ac4_2026-12-07.log`. Dry run (deadline passed): exit 3 without running AC4; DB read returned row 9476. Web pids 36348/47168 started 12-06 10:23, after the last SYS-285 code commit `d01cc13` (09:06): already on SYS-285, so no restart is needed before 07:00, and none should happen. AC3's health-check half still needs the trigger line saved somewhere QA can read (dev, before 12-07 05:30).

## Dev log (newest first, 1-3 lines per session)
- 2026-12-06: Committed red tests (`ac6866c`), added `newscrawler/tools/memory_monitor.py`, exposed `SourceWorker.current_pid`, wired 30 s 07:00 peak sampling into `run_scheduled_crawl.py` (`crawl_log` task `crawl_memory`) and the ADR-040 trigger line into `run_scheduled_health_check.py`, and ran `scripts/experiments/time_first_query_after_crawl.py` (logged in `EXPERIMENTS.md`); `tests/unit` `5130 passed, 6 skipped`; AC3 awaits 2 scheduled 07:00 crawls.

# OPS-65 (#595) -- Record web + crawler peak memory during the 07:00 crawl and print the ADR-040 trigger on the health line
Status: in-qa
Round: 0 / 3
Red commit: ac6866c
Contract frozen: 2026-12-05

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a sampler fed fake process tables (the crawl worker, a `uvicorn newscrawler.web.app` process, other processes), when it samples 3 times, then it reports the peak of (crawl + web) private commit and the per-process peaks, ignoring other processes and tolerating a process that exits mid-run. | `tests/unit/test_ops65_acceptance.py::test_ac1_peak_memory_sampler_tracks_combined_and_per_process_peaks_and_tolerates_exit` (passed) | yes |
| AC2 | unit | Given a recorded peak of `26.0 GB` against a `25.1 GB` trigger, when the health-check line is built, then it reads `ADR-040 trigger: MET (peak 26.0 / 25.1 GB)`; at `20.0 GB` it reads `not met`; with no run recorded it reads `no data`. | `tests/unit/test_ops65_acceptance.py::test_ac2_adr040_trigger_health_line` (passed) | yes |
| AC3 | run: 2 | The next 2 scheduled 07:00 crawls each write the sampled peak (every 30 s) into their `crawl_log` note, and the following health check prints the AC2 line. | Awaits the next 2 scheduled 07:00 WIB crawls (`crawl_log` task=`crawl_memory`) and following 05:30 health checks | no |
| AC4 | live: `venv\Scripts\python.exe scripts/experiments/time_first_query_after_crawl.py` | Given the web process running and a 07:00 crawl just finished, when 5 frozen questions are each retrieved twice, then the script prints first-call and second-call ms per question and the web process's working set before and after (recorded in EXPERIMENTS, not gated: the page-in question). | Ran against `http://127.0.0.1:8000`: working set `10429.2 MB -> 10432.2 MB` (`+3.0 MB`), private commit `13.769 GB -> 13.772 GB`, first median `3639.9 ms` (`max=5776.3 ms`), second median `705.5 ms` (`max=996.9 ms`); exit 0; logged in `EXPERIMENTS.md` | yes |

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

## Dev log (newest first, 1-3 lines per session)
- 2026-12-06: Committed red tests (`ac6866c`), added `newscrawler/tools/memory_monitor.py`, exposed `SourceWorker.current_pid`, wired 30 s 07:00 peak sampling into `run_scheduled_crawl.py` (`crawl_log` task `crawl_memory`) and the ADR-040 trigger line into `run_scheduled_health_check.py`, and ran `scripts/experiments/time_first_query_after_crawl.py` (logged in `EXPERIMENTS.md`); `tests/unit` `5130 passed, 6 skipped`; AC3 awaits 2 scheduled 07:00 crawls.

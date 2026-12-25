# OPS-94 (#732) -- Fast-lane poller hides a per-cycle KONTAN fetch failure (LocationParseError + 404) behind failed_sources: []
Status: ready-for-qa
Round: 0 / 3
Red commit: 49a93ae
Contract frozen: 2026-12-25

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a KONTAN sitemap fetch that raises `LocationParseError` or returns HTTP 404, when one poll cycle runs, then the `cycle_summary` lists a non-empty `failed_fetches` count for KONTAN and `scripts/check_fast_lane_lag.py` prints it. | `tests/unit/test_ops94_acceptance.py::test_ac1_*` | no |
| AC2 | live: venv\Scripts\python.exe scripts/check_fast_lane_lag.py --hours 24 | Given the next 24 h of polling, when the log is read, then KONTAN has 0 fetches with `status_code` 0 or 404. | live, run >= 24 h after the poller restarts on the fix (offline half: `test_ac2_*`) | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops94_acceptance.py -q`

## Out of scope
- Changing the OPS-86 AC3 lag window or schedule.
- Other sources' timeouts (DETIK ReadTimeout).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-25 dev: Red 49a93ae, Dev cc17756. KONTAN's index lists `tv` (404) and `pressrelease` (302 to `https://.kontan.co.id/news/`); the fast lane skips both hosts, `cycle_summary` and the lag script report `failed_fetches`. Dry run: 42 KONTAN fetches, all 200. tests/unit 7103 passed, 4 failed (test_ops70, same names on base 938593f), 8 skipped. Verify run with the main checkout's interpreter (no venv in the worktree). AC2 waits for rollout.

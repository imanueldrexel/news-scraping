# OPS-91 (#715) -- build_story_arc_dags commits its judge verdicts only at the end and judges serially, so a long run loses all its spend
Status: qa-passed
Round: 1 / 3
Red commit: b01b1c8
Contract frozen: 2026-12-21

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a build whose judge raises on pair N, when the build ends, then the verdicts of pairs 1..N-1 are already committed to `story_arc_pair_cache` and a rerun never re-judges them. | | yes |
| AC2 | unit | Given a build with 100 borderline pairs and a fake judge that takes 50 ms per call, when it runs, then wall time is at most 2 s and every verdict is cached. | | yes |
| AC3 | unit | Given a stopped build with `--daily-cap-usd 0.15`, when the daily cap or a wall-clock limit is reached, then the build stops judging, keeps the cached verdicts and exits 0. | | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops91_acceptance.py -q`

## Out of scope
- The judge prompt, model choice and the ADR-053 `$0.15/day` cap value.
- Edge precision evaluation (`scripts/eval_story_arc_dags.py`).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | Rule 10 | Post-Red edit to test_ac1_concurrent (20 -> 15 pairs, hub threshold); documented in Dev log, assertions unchanged -> allowed | noted |
| N2 | 1 | NIT | -- | Verdict cache commits also when --dry-run (judge spend is real, so intended) | noted |

## Dev log (newest first, 1-3 lines per session)
2026-12-21 dev r1: SQLPairCache.put commits per verdict; core judge loop uses a bounded ThreadPoolExecutor (cache writes stay on the main thread, in-flight calls reserved at the ceiling); --judge-workers (8) and --max-wall-seconds added; cap/wall stop exits 0. Verify 8 passed; sys340+ops91 22 passed; integration 805 passed, 1 skipped; tests/unit 6675 passed, 8 skipped. Fixture-only edit after Red SHA: test_ac1_concurrent used 20 pairs = 40 events = hub threshold (5%), changed to 15; assertions unchanged. USD 0.0000.

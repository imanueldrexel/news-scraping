# OPS-91 (#715) -- build_story_arc_dags commits its judge verdicts only at the end and judges serially, so a long run loses all its spend
Status: in-dev
Round: 0 / 3
Red commit: (none yet)
Contract frozen: 2026-12-21

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a build whose judge raises on pair N, when the build ends, then the verdicts of pairs 1..N-1 are already committed to `story_arc_pair_cache` and a rerun never re-judges them. | | no |
| AC2 | unit | Given a build with 100 borderline pairs and a fake judge that takes 50 ms per call, when it runs, then wall time is at most 2 s and every verdict is cached. | | no |
| AC3 | unit | Given a stopped build with `--daily-cap-usd 0.15`, when the daily cap or a wall-clock limit is reached, then the build stops judging, keeps the cached verdicts and exits 0. | | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops91_acceptance.py -q`

## Out of scope
- The judge prompt, model choice and the ADR-053 `$0.15/day` cap value.
- Edge precision evaluation (`scripts/eval_story_arc_dags.py`).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)

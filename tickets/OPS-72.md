# OPS-72 (#621) -- Blinded ablation of agent instruction text (full vs domain-only vs minimal) on OPS-70 and SYS-288, prune rule pre-registered
Status: in-qa
Round: 0 / 3
Red commit: 7fa047a
Contract frozen: 2026-12-08

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given the harness's snapshot builder, when it builds A, B and C, then the three trees differ only in the text files the condition lists (no `.py`, test or config file differs). | tests/unit/test_ops72_acceptance.py::test_ac1_* (5) | yes |
| AC2 | unit | Given a stream-json transcript, when the leak audit parses it, then it lists every file the run read and flags any path outside the run's own clone. | tests/unit/test_ops72_acceptance.py::test_ac2_the_audit_lists_reads_and_flags_paths_outside_the_clone | yes |
| AC3 | live: venv\Scripts\python.exe scripts/experiments/ablation/score.py --check | Given the 18 runs, when the scorer runs, then it prints one row per run, one median per condition, and the prune decision as the rule computes it. | score.py --check: 18 rows, medians A 19.5 / B 18.5 / C 19.0, DELETE A\B, DELETE B\C, rc 0 | yes |
| AC4 | owner | The deletions follow the computed decision and nothing else. | CLAUDE.md == conditions.MINIMAL_CLAUDE_MD byte for byte; .claude/skills/implement-issue/ removed; nothing else deleted (carve-out kept) | owner |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops72_acceptance.py -q`

## Out of scope
- Landing either task's fix (OPS-70 and SYS-288 stay open for their own dev rounds).
- More tasks, more replicates, or re-running after seeing the scores.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-08: 18/18 runs graded (6 re-run after the account usage limit, C rebuilt before any C run, DBT-90 path fixed in grade.py). Rule: DELETE A\B and B\C -> CLAUDE.md is C's text, implement-issue skill deleted. Process gap (B/C never hand off) became OPS-73 #624. Result entry in EXPERIMENTS.md.

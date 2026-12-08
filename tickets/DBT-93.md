# DBT-93 (#630) -- The OPS-71 commit-history replay applies the live QA queue cap: tests/unit is red whenever 6+ tickets await QA
Status: in-qa
Round: 0 / 3
Red commit: 2b0b92b
Contract frozen: 2026-12-08

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given the live repo has 6 tickets awaiting QA review, when the OPS-71 history replay runs, then it rejects no historical commit. | tests/unit/test_dbt93_acceptance.py::test_ac1_history_replay_passes_with_the_live_queue_over_the_cap | yes |
| AC2 | unit | Given a tree with 6 in-qa ledgers, when a new red commit's message is checked against it, then it is still refused (OPS-74 AC5). | tests/unit/test_dbt93_acceptance.py::test_ac2_a_new_red_commit_is_still_refused_at_the_cap + test_ops74_acceptance AC5 | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_dbt93_acceptance.py tests/unit/test_ops74_acceptance.py -q`

## Out of scope
- The cap's size and its `Queue-cap: owner` trailer (OPS-74).
- Other tests that read live ledgers.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-08: The OPS-71 history replay calls check_commit_msg(f, root=<empty dir>): message form only, not the live queue cap or staged migrations. Found because 8 ledgers awaited QA after this session hand-offs and the full run went red (152 replayed red commits refused). Verify (with OPS-71): 64 passed.

# DBT-93 (#630) -- The OPS-71 commit-history replay applies the live QA queue cap: tests/unit is red whenever 6+ tickets await QA
Status: qa-passed (round 1, 2026-12-09; issue stays open until the QA ledger commit on imanueldrexel/dbt-93-qa merges to dev; fix fdec9be already on dev)
Round: 1 / 3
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
| N1 | 1 | NIT | - | test_ops71_acceptance.py `test_ac3_a_ticket_commit_without_refs_is_rejected` / `test_ac3_untyped_or_referenced_commits_pass` still call check_commit_msg with the live root, so a staged new migration would still flip the `fix(pipeline)` case; covered by Out of scope (other tests that read live state). | not filed | noted |

## Dev log (newest first, 1-3 lines per session)
- 2026-12-09 QA r1 (6edef6a): verify 25 passed rc 0; Verify + test_ops71: 64 passed; tests/unit 5291 passed, 6 skipped, 0 failed; no tampering since 2b0b92b (empty diff); 2b0b92b..fdec9be touches only test_ops71_acceptance.py (+3/-1, replay passes root=<empty dir>) and this ledger, no product code. Mutants in a git-archive scratch copy (history fetched, removed after): M1 replay back to live root -> AC1 red; M2 cap `>=`->`>` -> AC2 + OPS-74 AC5 red; M3 cap disabled -> AC2 + OPS-74 AC5 red; M4 cap reads ROOT not root -> AC1, AC2, OPS-74 AC5 red; baseline 26 passed. Edges: staged new migration -> replay green with fix, red with fix reverted, and a real commit is still refused (DBT-22 rule, rc 1); 7 real in-qa ledgers in the tree -> replay green, new red commit refused (9 await, rc 1). One NIT (N1). PASS.
- 2026-12-08: The OPS-71 history replay calls check_commit_msg(f, root=<empty dir>): message form only, not the live queue cap or staged migrations. Found because 8 ledgers awaited QA after this session hand-offs and the full run went red (152 replayed red commits refused). Verify (with OPS-71): 64 passed.

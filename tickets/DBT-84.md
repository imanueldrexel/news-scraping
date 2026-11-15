# DBT-84 (#467) -- OPS-50 hook tests miss the forced-continue cap value, the Out-of-scope write and the legacy init path
Status: qa-passed
Round: 1 / 3
Red commit: 9ec20f5
Contract frozen: 2026-11-15

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given each of the three mutants above applied to a copy of `scripts/ticket.py`, when `tests/unit/test_dev_qa_hooks.py` runs against it, then at least one test fails; on the unmutated file all pass. | | yes |
| AC2 | unit | Given a red Verify and repeated Stop calls with `stop_hook_active` true, when the hook runs, then exactly 3 calls block and the 4th allows, asserted with the literal 3, not the constant. | | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_dev_qa_hooks.py -q`

## Out of scope
- Changing `scripts/ticket.py` behaviour.
- The other 13 mutants QA ran (all killed).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## QA log
- 2026-11-15 round 1, HEAD, red 9ec20f5: acceptance file test_dbt84_acceptance.py and scripts/ticket.py unchanged since red (empty diff; Out of scope respected). Verify 27 passed; tests/unit 4440 passed.
- AC1: base copy 27 passed; M5 (cap=4), M12 (init writes []), M14 (init drops done-when fallback) each -> 1 failed in test_dev_qa_hooks.py (tree copy). AC2: test_three_forced_continues_block_and_the_fourth_allows asserts [True,True,True,False] with literals; M5 red.

## Dev log (newest first, 1-3 lines per session)
2026-11-15: three guard tests added to test_dev_qa_hooks.py (out-of-scope write, legacy init, literal-3 cap); mutants M5/M12/M14 now killed. AC2 already passed at red. unit 4437 pass.

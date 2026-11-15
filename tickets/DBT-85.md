# DBT-85 (#468) -- No test guards the number guard's corpus being the terkait articles only (SYS-82 mutant survives)
Status: qa-passed
Round: 1 / 3
Red commit: 795a730
Contract frozen: 2026-11-15

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given an answer whose inti has a number that appears only in an article listed in `tidak_terkait`, when `story_summary.parse` runs, then it raises `Rejected` with reason `number`. | | yes |
| AC2 | unit | Given the same number in an article listed in `terkait`, when `parse` runs, then it returns a `StorySummary`. | | yes |
| AC3 | unit | Given the mutant that joins all article texts for the number guard, when `tests/unit` runs, then AC1's test fails. | | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_dbt85_acceptance.py -q`

## Out of scope
- Any change to `story_summary.py` behaviour (the code already does this).
- The subject check (`off_subject`) and the generator's `terkait` filtering (already killed).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## QA log
- 2026-11-15 round 1, red 795a730: acceptance file unchanged since red; no newscrawler/ diff (Out of scope respected). Verify 3 passed; tests/unit 4440 passed.
- AC1/AC2 pass. AC3: my own mutant (story_summary.py:245 joins every text, tree copy) -> test_ac1 and test_ac3 red; unmutated 3 passed.
- NIT: test_ac3 execs a source-text mutant and breaks if line 245 is reworded (count==1 assert): loud, not silent.

## Dev log (newest first, 1-3 lines per session)
2026-11-15: test-only ticket (code already correct, Out of scope): 3 guard tests in test_dbt85_acceptance.py; AC3 mutant (join every text) loaded from a copy of story_summary.py and shown not refused.

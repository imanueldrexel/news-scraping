# DBT-86 (#469) -- No test guards the fallback's per-section cap in newsletter_edition._pick (SYS-83 mutant survives)
Status: qa-passed
Round: 1 / 3
Red commit: b9cb711
Contract frozen: 2026-11-15

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given candidates where one section holds the 4 highest-portal stories and the editor fails twice, when the deterministic fallback runs, then at most `policy.max_per_section` of its picks come from that section. | tests/unit/test_dbt86_acceptance.py::test_ac1_the_fallback_takes_at_most_max_per_section_from_one_section | yes |
| AC2 | unit | Given the mutant `< 99` at `_pick`, when `tests/unit` runs, then AC1's test fails. | mutant `< 99` at newsletter_edition.py:251 in a scratch edit: `assert 4 == 2` (restored with git checkout) | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_dbt86_acceptance.py -q`

## Out of scope
- Any change to `newsletter_edition.py` behaviour.
- The editor-answer quota check (killed) and the other SYS-83 rules (DBT-57).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-11-15 round 1: test-only. The guard passes on correct code (cannot be red); AC2 shown by the `< 99` mutant failing it (4 == 2).

## QA log
- 2026-11-15 round 1 (HEAD d056f86, red b9cb711): Verify 1 passed; tests/unit 4446 passed, 5 skipped (integration not run, no DB code). Tamper diff b9cb711..HEAD on test_dbt86_acceptance.py: empty. No newscrawler/ change since the red commit (Out of scope held).
- AC1: test asserts the Pasar-heavy fallback picks exactly max_per_section (2) from one section; passes at HEAD.
- AC2: mutants at _pick in a tree copy: `< 99`, `<= max_per_section`, `< 1`, cap removed: all KILLED by the new test. Under `< 99` the 70 pre-existing newsletter_edition tests still pass, so the gap was real and only the new test closes it.
- NIT: the test imports helpers (_Editor, _sections, D) from test_newsletter_edition.py, so renaming them there breaks it.

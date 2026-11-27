# DBT-76 (#348) -- Newsletter clusters are untyped dicts: give the plan's stories a Story type (split from DBT-75)
Status: in-qa
Round: 0 / 3
Red commit: 793199a
Contract frozen: 2026-11-28

## Acceptance criteria (derived from the issue's Done-when; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | The digest and edition for the 8 DBT-75 fixture days are byte-identical before/after (`cmp_generator` method, EXPERIMENTS.md DBT-75). | tests/unit/test_dbt76_acceptance.py::test_ac1_eight_fixture_days_byte_identical_before_after | yes |
| AC2 | unit | No `cluster["…"]` / `cluster.get("…")` remain in `newscrawler/core/newsletter_*` or `story_*` (a unit test greps). | tests/unit/test_dbt76_acceptance.py::test_ac2_no_cluster_dict_access_in_newsletter_or_story_modules | yes |
| AC3 | unit | Mutants on `Story.apply` (terkait-only headline, links and outlets) are killed. | tests/unit/test_dbt76_acceptance.py::test_ac3_story_apply_terkait_only_and_mutants_killed | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_dbt76_acceptance.py -q`

## Out of scope
- (none listed)

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-11-28: replaced untyped cluster dicts with `Story` dataclass (`Story.apply` replacing `_apply_story`) across `newsletter_generator.py`, `newsletter_edition.py`, `story_grouping.py`, `nli_shadow.py`, 13 test files, and `scripts/experiments/` + QA harnesses/mutants. Verify 10/10 passed (8/8 fixture days byte-identical, 0 dict accesses, 3/3 `Story.apply` mutants killed); `qa_newsletter_244` 49/49 passed; `tests/unit` 4847 passed / 6 skipped / 2 pre-existing `test_repo_hygiene.py` failures on uncommitted-deleted `HANDOFF_2026-09-20.md`.

# DBT-76 (#348) -- Newsletter clusters are untyped dicts: give the plan's stories a Story type (split from DBT-75)
Status: qa-passed
Round: 1 / 3
Red commit: 793199a
Contract frozen: 2026-11-28

## Acceptance criteria (derived from the issue's Done-when; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | The digest and edition for the 8 DBT-75 fixture days are byte-identical before/after (`cmp_generator` method, EXPERIMENTS.md DBT-75). | tests/unit/test_dbt76_acceptance.py::test_ac1_eight_fixture_days_byte_identical_before_after | yes (QA r1 11-29: 8/8 passed; 5/6 mutants red, N1) |
| AC2 | unit | No `cluster["…"]` / `cluster.get("…")` remain in `newscrawler/core/newsletter_*` or `story_*` (a unit test greps). | tests/unit/test_dbt76_acceptance.py::test_ac2_no_cluster_dict_access_in_newsletter_or_story_modules | yes (QA r1 11-29: passed; mutant red) |
| AC3 | unit | Mutants on `Story.apply` (terkait-only headline, links and outlets) are killed. | tests/unit/test_dbt76_acceptance.py::test_ac3_story_apply_terkait_only_and_mutants_killed | yes (QA r1 11-29: passed; 3/3 QA mutants red) |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_dbt76_acceptance.py -q`

## Out of scope
- (none listed)

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | - | mutant `Candidate.portals` -> `len(cluster.articles)` survives AC1: every fixture cluster has 3 articles from 3 outlets (`_fixture_day`), so outlets vs articles is invisible; killed by test_newsletter_edition.py | open |
| N2 | 1 | NIT | - | the change also rewrote the fixture builders of other tickets' red tests (test_sys135/151/230/231/89_acceptance.py); assertions unchanged, noted as "13 test files" in this Dev log | open |

## Dev log (newest first, 1-3 lines per session)
- 2026-11-28: replaced untyped cluster dicts with `Story` dataclass (`Story.apply` replacing `_apply_story`) across `newsletter_generator.py`, `newsletter_edition.py`, `story_grouping.py`, `nli_shadow.py`, 13 test files, and `scripts/experiments/` + QA harnesses/mutants. Verify 10/10 passed (8/8 fixture days byte-identical, 0 dict accesses, 3/3 `Story.apply` mutants killed); `qa_newsletter_244` 49/49 passed; `tests/unit` 4847 passed / 6 skipped / 2 pre-existing `test_repo_hygiene.py` failures on uncommitted-deleted `HANDOFF_2026-09-20.md`.

## QA round 1 (2026-11-29 08:5x WIB, HEAD c0ce2aa, red 793199a) -- PASS
- verify 10 passed; tests/unit 4853 passed, 6 skipped, 2 failed (test_repo_hygiene x2, uncommitted HANDOFF_*.md deletions; not this diff). No DB code: integration not run.
- red-test diff since 793199a: empty.
- AC1: old (13fbb24) vs new generator+edition+grouping, 8 fixture days (1/3/8/14 x valid/refused), digest, edition and save_digest row byte-identical; method matches EXPERIMENTS DBT-75. AC2: grep test passes; mutant adding a `cluster.get("...")` red. AC3: Story.apply terkait-only; QA mutants (related, source_text, headline from all articles) red.
- Mutants (scratch worktree, scripts/experiments/qa_20261129/qa_mutants.py DBT-76): 9/10 killed; survivor N1.
- Live: the 2026-11-28 12:00 WIB newsletter (crawl_log 8335, completed, edition 2026-11-27-ringkas.md) ran on this code (commit 11-28 00:48 WIB).
- Out of scope: none listed; diff is the Proposal's file set.


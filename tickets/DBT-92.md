# DBT-92 (#623) -- seed_entity_aliases.py and check_entity_central_parity.py import newscrawler without load_dotenv: they run on default DB settings
Status: qa-passed (round 1, 2026-12-08)
Round: 1 / 3
Red commit: 72c1c25
Contract frozen: 2026-12-08

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given `scripts/*.py`, when the OPS-71 load_dotenv lint runs with no frozen exceptions, then every script that imports `newscrawler` calls `load_dotenv()` on an earlier line. | tests/unit/test_dbt92_acceptance.py::test_ac1_every_script_loads_dotenv_before_newscrawler | yes |
| AC2 | unit | Given `newscrawler/tools/repo_rules.py`, when it is read, then `FROZEN_DOTENV` is empty (no script is exempt). | tests/unit/test_dbt92_acceptance.py::test_ac2_no_script_is_exempt | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_dbt92_acceptance.py -q`

## Out of scope
- `scripts/experiments/` (throwaway probes).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-08: Both scripts call load_dotenv(<repo>/.env) before importing newscrawler; FROZEN_DOTENV is empty. Verify 2 passed (with OPS-71: 42). Imported with POSTGRES_DB_PORT unset, seed_entity_aliases now sees it (before: not).
- 2026-12-08 QA r1 (fdec9be): verify 2 passed; tests/unit 5285 passed, 6 skipped; no tampering since 72c1c25; both scripts imported with POSTGRES_* unset and cwd outside the repo now hold the .env values (pre-fix seed script: none); mutants M1 (no load_dotenv) M2 (load_dotenv after newscrawler) M3 (frozen entry back) all red. PASS.

# OPS-74 (#625) -- Guard rails OPS-72 deleted from CLAUDE.md are held by no check (prod migration, one worker, prototype dirs, QA cap)
Status: qa-passed (2026-12-08)
Round: 1 / 3
Red commit: 9486c44
Contract frozen: 2026-12-08

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a connection to `newsaggregator`, when `migrate.py` would apply or seed without `--prod`, or with `--prod` and no `backup_db.py` dump newer than 6 h, then it changes nothing and exits non-zero with a message naming DBT-22; `newsaggregator_test` is unaffected. | tests/unit/test_ops74_acceptance.py::test_ac1_* (6); live: real psycopg2 conn to newsaggregator refused, newsaggregator_test allowed | yes |
| AC2 | unit | Given a commit that adds a `scripts/migrate_*.sql`, when its message has no `tests/integration ... N passed` line, then the commit-msg hook refuses it, naming DBT-22. | test_ac2_* (2); live: .githooks/commit-msg with a staged scripts/migrate_zz_probe.sql -> rc 1, with the line -> rc 0 | yes |
| AC3 | unit | Given the web app started with more than one uvicorn worker (`--workers N`, or `WEB_CONCURRENCY` > 1), when it starts, then it refuses with a message saying sessions and pending turns live in memory; one worker starts as before. | test_ac3_* (6); live: uvicorn --workers 2 on a private port never served /api/health (12 refusals), 1 worker -> 200 | yes |
| AC4 | unit | Given `services/`, `shared/`, `model_inference/`, root `docker-compose.yml` or `.env.example`, when live code imports them or any of their files changes, then `repo_rules` reports it as the abandoned prototype. | test_ac4_* (6); live: `from shared import` in web_copy.py and a byte added to services/ both reported by check_all | yes |
| AC5 | unit | Given 6 or more ledgers at `Status: in-qa` without HELD, when a `test(<ID>): acceptance tests (red)` commit has no `Queue-cap: owner` trailer, then the commit-msg hook refuses it and lists the queue. | test_ac5_* (2); live: ledgers give OPS-71/72/73 + SYS-135 (4 < 6), the real hook passes a red commit | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops74_acceptance.py -q`

## Out of scope
- `rejected_filter`: `tests/integration/test_sitemap_terminal_state_live.py` already holds it.
- Scraper judgement: it moves to a path-scoped `.claude/rules/` file; it is not a check.
- Other writers to `newsaggregator`.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | - | A migration renamed into `scripts/migrate_*.sql` (`R` in `git diff --cached --name-status`) is not an `A` and skips the DBT-22 line check | logged |
| N2 | 1 | NIT | - | `worker_count` raises ValueError at import on a non-integer `--workers`/`WEB_CONCURRENCY` | logged |

QA round 1 (2026-12-08, audited 448fb93): Verify 23 passed; `tests/unit` 5252 passed, 6 skipped; `tests/integration` 291 passed, 1 skipped (migrate.py changed). Tampering: `git diff 9486c44..HEAD -- tests/unit/test_ops74_acceptance.py` = one added test (path-scoped rules name only existing paths), nothing changed or deleted. Mutants 16/17 killed; the survivor (`if not prod` -> `if False`) is equivalent: without --prod the age passed is None, so it still refuses with DBT-22. Live: AC1 migrate.py on newsaggregator under PGOPTIONS default_transaction_read_only=on -> no flag rc 1, --seed-existing rc 1, --prod (newest dump 11.1 h) rc 1, all DBT-22; AC2 scratch git repo, staged `scripts/migrate_zz_qa_probe.sql` -> rc 1 naming DBT-22, with the integration line rc 0; AC3 uvicorn --workers 2 on :8793 -> 152 refusals, /api/health never 200; 1 worker on :8794 -> 200 after 44 s; AC5 scratch ledgers 6x in-qa -> red commit rc 1 listing SYS-901..906, `Queue-cap: owner` rc 0; real queue = OPS-74, SYS-135. Out of scope: untouched.

## Dev log (newest first, 1-3 lines per session)
- 2026-12-08: 4 of the 6 guard rails OPS-72 deleted are now checks (migrate.py prod guard + commit-msg DBT-22 line, single_worker, prototype digest/imports, QA cap at the red commit). rejected_filter already held: removing its SQL clause fails tests/integration/test_sitemap_terminal_state_live.py. Scraper judgement -> .claude/rules/scrapers.md (path-scoped); 'base Crawler drops soft verticals' deleted (test_soft_branch_drop.py holds it). Drift: SYS-135's ledger lacks HELD though gh has status: qa-held.

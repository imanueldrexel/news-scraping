# OPS-52 (#493) -- check_crawlers judges a source STALE from one name-picked branch, so OKEZONE's dormant economy/inspirasibisnis makes it STALE every day
Status: passed
Round: 1 / 3
Red commit: 610ff14
Contract frozen: 2026-11-21

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a source whose first finance-matching branch's newest entry is older than `HEALTH_STALE_LISTING_DAYS` and whose second finance-matching branch has an entry from today, when the check classifies it, then the status is not `STALE`. | `tests/unit/test_ops52_acceptance.py::test_ac1_a_fresh_second_finance_branch_keeps_the_source_out_of_stale` | yes (QA r1: passed; mutants fix reverted / keeps the stalest -> red) |
| AC2 | unit | Given a source whose finance-matching branches are all older than `HEALTH_STALE_LISTING_DAYS`, when the check classifies it, then the status is `STALE`. | `tests/unit/test_ops52_acceptance.py::test_ac2_every_finance_branch_old_is_stale` (passes at HEAD by construction: a guard) | yes (QA r1: passed; mutant non-finance branches counted -> red) |
| AC3 | live: `venv\Scripts\python.exe scripts/check_crawlers.py --website OKEZONE --sample-size 2` | Given the change, when the check runs, then OKEZONE's status is `OK`. | dev run 2026-11-21: OKEZONE OK, economy/inspirasibisnis sampled 2/2 (2331ch), newest listed 2026-11-21 (age 0) | yes (QA r1 LIVE 19:3x: exit 0, OKEZONE OK, economy/insp 2/2 2331ch) |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops52_acceptance.py -q`

## Out of scope
- Dropping or delisting OKEZONE's dormant branches from the crawl.
- Changing `HEALTH_STALE_LISTING_DAYS` or the other statuses' rules.
- Sampling more than one branch for the detail (extraction) check.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-11-21 dev r1: check_one reads the other finance-matching branches' listings when the sampled one is older than HEALTH_STALE_LISTING_DAYS and keeps the freshest age; detail sampling unchanged. Verify 2 passed, tests/unit 4619 passed, live OKEZONE OK.

## QA round 1 (2026-11-21 evening, HEAD 424b314, red 610ff14) -- PASS
- Verify 2 passed; tests/unit 4621 passed, 6 skipped, 0 failed. Red-test diff since 610ff14: empty.
- Mutants (scratch copy, scripts/experiments/qa_20261121b/qa_mutants_unit_output.txt): 3/3 killed.
- LIVE (read-only; --report-dir to the scratchpad so crawler_health/ is untouched): check_crawlers --website OKEZONE --sample-size 2 -> exit 0, OK.
- Review: a failed secondary-branch fetch returns [] from Crawler._scrape (no new exception path); detail sampling unchanged; HEALTH_STALE_LISTING_DAYS unchanged. Out of scope holds. No findings.

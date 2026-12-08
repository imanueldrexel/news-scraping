# DBT-91 (#622) -- WEB_URL_DICT is dead and drifted (no ERAID), URL.REQNEWS is orphaned: crawler registration is three places, not four
Status: in-qa
Round: 0 / 3
Red commit: 7067cb1
Contract frozen: 2026-12-08

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given the registries, when the OPS-71 registry lint runs with no frozen exceptions, then `WebsiteName`, `URL` and `CRAWLER_DICT` hold the same names. | tests/unit/test_dbt91_acceptance.py::test_ac1_the_three_registries_hold_the_same_names | yes |
| AC2 | unit | Given the tree, when it is searched, then no module outside `scripts/experiments/` defines or reads `WEB_URL_DICT`. | tests/unit/test_dbt91_acceptance.py::test_ac2_no_module_outside_experiments_defines_or_reads_web_url_dict | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_dbt91_acceptance.py -q`

## Out of scope
- Re-enabling or retiring any source.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-08: Deleted newscrawler/core/crawler_url_list.py (WEB_URL_DICT; its one reader, CrawlerServiceImpl.web_url_dict, was never read) and URL.REQNEWS; the registry lint checks 3 registries with FROZEN_REGISTRY empty; OPS-71/GRIDID test fixtures drop WEB_URL_DICT. Verify 2 passed; affected tests 355 passed, 6 skipped.

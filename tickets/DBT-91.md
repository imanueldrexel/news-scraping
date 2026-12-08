# DBT-91 (#622) -- WEB_URL_DICT is dead and drifted (no ERAID), URL.REQNEWS is orphaned: crawler registration is three places, not four
Status: qa-passed (round 1, 2026-12-08)
Round: 1 / 3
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
| N1 | 1 | NIT | -- | OPS-71 AC1 (closed ticket) still names `WEB_URL_DICT`; its test case for that registry was removed with the file (Dev-log noted). The AC text is the owner's to change | logged |
| N2 | 1 | NIT | -- | dev edited QA-owned `tests/qa/qa_1208/test_qa_ops71_core_layer.py` (fixture line for the deleted file only) | logged |

## Dev log (newest first, 1-3 lines per session)
- 2026-12-08: Deleted newscrawler/core/crawler_url_list.py (WEB_URL_DICT; its one reader, CrawlerServiceImpl.web_url_dict, was never read) and URL.REQNEWS; the registry lint checks 3 registries with FROZEN_REGISTRY empty; OPS-71/GRIDID test fixtures drop WEB_URL_DICT. Verify 2 passed; affected tests 355 passed, 6 skipped.
- 2026-12-08 QA r1 (fdec9be): verify 2 passed; tests/unit 5285 passed, 6 skipped; no tampering since 7067cb1; CrawlerServiceImpl imports, CRAWLER_DICT 29; no web_url_dict reader left; mutants (git-init scratch so AC2's ls-files sees files) M1 REQNEWS back, M2 frozen entry back, M3 ERAID out of CRAWLER_DICT, M4 crawler_url_list.py restored: all red. PASS.

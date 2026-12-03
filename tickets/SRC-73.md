# SRC-73 (#571) -- IDNTIMES: list every hard-news leaf (business, news, science, health, regional), not only business
Status: in-qa
Round: 0 / 3
Red commit: ed2008d
Contract frozen: 2026-12-03

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a fixture index with one `sitemap-news.xml` leaf each of: finance (`business`), hard news (`news`, `health`), a regional subdomain, soft (`food`, `hype`, `korea`, `fiction`, `sport`, `travel`) and a `sitemap-web.xml`/`sitemap-image.xml` twin, when `_get_branches` runs, then the key set is exactly the finance + hard-news + regional leaves, and no key is a URL. | tests/unit/test_src73_acceptance.py::test_ac1_finance_hard_news_and_regional_leaves_are_the_key_set | yes |
| AC2 | unit | Given the widened key set, when the crawler is registered, then `is_soft_branch` is False for every key and `drop_soft_branches` keeps all of them (no `SOFT_BRANCH_EXCEPTIONS` entry that the category gate also denies, SRC-52). | tests/unit/test_src73_acceptance.py::test_ac2_no_widened_key_is_soft_and_the_drop_keeps_them_all | yes |
| AC3 | live: `venv\Scripts\python.exe scripts/experiments/probe_branch_scope.py --website IDNTIMES --fail-on-url-keys` | Given prod, when it runs, then exit 0, `soft=0`, branches > 1, and the issue carries one row per live leaf (in/out + 3 sample titles from `sample_branch_titles.py --website IDNTIMES --all-kept`). | live probe 2026-12-03: exit 0, n=18 soft=0 URL keys=0; leaf table on #571 | yes |
| AC4 | run: 1 | Given the next scheduled crawl, then IDNTIMES's `crawl_log` row is `completed` with no `SitemapIndexUnavailable`, and the issue records its listed URLs per day (feeds SYS-39/41 sizing). | next scheduled crawl (crawl_log + sitemaps per day) | pending |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src73_acceptance.py -q`

## Out of scope
- The filter, the topic model, extraction cost or provider (the owner is moving LLM calls to GLM separately).
- The other eight SRC-34 sources; any backfill of past days.
- The site extractor; new per-source throttles (tighten from measurements, not here).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-03 dev r0: red ed2008d; www hard leaves + 12 regional sub-indexes (EXTRA_INDEX_URLS, keys <region>/<section>), soft skipped by section name; SOURCE_SOFT_LEAVES[IDNTIMES]=men/life/timmysirobot/lokal-berdaya. automotive kept (gold mixed); science soft -> SRC-78 #579. AC4 waits on the next scheduled crawl.

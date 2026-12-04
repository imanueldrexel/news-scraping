# SRC-77 (#575) -- LIPUTAN6: list every hard-news leaf (news, regional, global, saham, ...), not only bisnis
Status: in-qa
Round: 0 / 3
Red commit: 35672e0
Contract frozen: 2026-12-04

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a fixture index with `<section>/sitemap-news.xml` leaves for finance (`bisnis`, `saham`), hard news (`news`, `regional`, `global`), soft (`bola`, `lifestyle`, `showbiz`, `photo`, `video`, `opini`) and `<section>/sitemap-archive.xml` entries, when `_get_branches` runs, then the key set is exactly the finance + hard-news leaves, no soft or archive key, and no key is a URL. | tests/unit/test_src77_acceptance.py::test_ac1_key_set_is_exactly_the_finance_and_hard_news_leaves | yes |
| AC2 | unit | Given the widened key set, then `is_soft_branch` is False for every key, and any `SOFT_BRANCH_EXCEPTIONS` entry is one the category gate does not also deny (SRC-52). | tests/unit/test_src77_acceptance.py::test_ac2_no_widened_key_is_soft_and_exceptions_are_not_category_denied | yes |
| AC3 | live: `venv\Scripts\python.exe scripts/experiments/probe_branch_scope.py --website LIPUTAN6 --fail-on-url-keys` | Given prod, when it runs, then exit 0, `soft=0`, branches > 1, and the issue carries one row per live leaf (in/out + 3 sample titles from `sample_branch_titles.py --website LIPUTAN6 --all-kept`), with `feeds`, `tag`, `islami`, `hot`, `on-off` decided. | live probe 2026-12-04: exit 0, n=8 soft=0 URL keys=0; leaf table on #575 | yes |
| AC4 | run: 1 | Given the next scheduled crawl, then LIPUTAN6's `crawl_log` row is `completed` with no `SitemapIndexUnavailable`, and the issue records its listed URLs per day. | waits on the next scheduled crawl after the commit | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src77_acceptance.py -q`

## Out of scope
- The `bisnis` pattern repair itself (SRC-69); the filter; extraction cost or provider; the other SRC-34 sources; backfill; the site extractor.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-04 dev r0: red 35672e0; every live `<section>/sitemap-news.xml` keyed by section (`[a-z0-9-]+`, so cek-fakta), soft skipped by name; SOURCE_SOFT_LEAVES[LIPUTAN6]=islami/citizen6 (sampled). saham/feeds/tag gone from the index, hot/on-off archive-only.
  Superseded assertions updated (not this ticket's red tests): SRC-69 test_ac1 (bisnis-only -> bisnis+news, SRC-69 scoped itself to 'the one section kept today') and test_liputan6_crawler. AC4 waits on the next scheduled crawl.

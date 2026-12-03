# SRC-74 (#572) -- SUARA: list every hard-news section's sitemap-news.xml, not only bisnis
Status: in-dev
Round: 0 / 3
Red commit: (none yet)
Contract frozen: 2026-12-03

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a fixture index with `<section>/sitemap-news.xml`, `sitemap-web.xml` and `sitemap-image.xml` entries for hard-news, soft and undecided sections, when `_get_branches` runs, then the key set is exactly the hard-news sections' news leaves (never `-web`/`-image`), and no key is a URL. | | no |
| AC2 | unit | Given the widened key set, then no key is a soft vertical by `is_soft_branch` or `SOURCE_SOFT_LEAVES['SUARA']`, and any `SOFT_BRANCH_EXCEPTIONS` entry is one the category gate does not also deny (SRC-52). | | no |
| AC3 | live: `venv\Scripts\python.exe scripts/experiments/probe_branch_scope.py --website SUARA --fail-on-url-keys` | Given prod, when it runs, then exit 0, `soft=0`, branches > 1, and the issue carries one row per live section (in/out + 3 sample titles from `sample_branch_titles.py --website SUARA --all-kept`), with `otomotif` and `bri` decided. | | no |
| AC4 | run: 1 | Given the next scheduled crawl, then SUARA's `crawl_log` row is `completed` with no `SitemapIndexUnavailable`, and the issue records its listed URLs per day. | | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src74_acceptance.py -q`

## Out of scope
- The filter, extraction cost or provider (the GLM move is separate), the other SRC-34 sources, backfill, the site extractor.
- Suara regional sub-brands outside `www.suara.com`.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)

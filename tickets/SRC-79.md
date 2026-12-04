# SRC-79 (#587) -- WARTAEKONOMI: 2-day homepage listing freshness poll (E2b) before its homepage carries the fast lane's instant alerts
Status: in-dev
Round: 0 / 3
Red commit: (none yet)
Contract frozen: 2026-12-04

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given homepage HTML with `wartaekonomi.co.id/readNNNNNN/<slug>` links (repeated, plus non-article links), when `scripts/experiments/probe_homepage_freshness.py`'s `parse_homepage()` runs, then it returns each article link once, in the crawler's `_get_link` form, and no other link. | | no |
| AC2 | unit | Given per-day lags (first homepage sighting − the page's `datePublished`) and a coverage ratio, when `verdict()` runs, then: it returns `PASS` only if both days' p90 is <= 30.0 min **and** both days' coverage is >= 0.95; a day with n = 0 is `UNMEASURED` and fails; a page with no `datePublished` counts as unjoined, never as lag 0. | | no |
| AC3 | run: 2 | Given a Task Scheduler entry for 2 trading days (06:30-20:00 WIB, 300 s), then each day writes `reports/homepage_freshness_wartaekonomi_<date>.json` with every pass recorded. | | no |
| AC4 | live: `venv\Scripts\python.exe scripts/experiments/probe_homepage_freshness.py --verdict` | Given both reports and prod (read-only), run after the second day's following 19:00 crawl, then it prints per day: n, p50, p90 and unjoined; coverage: the share of WARTAEKONOMI `articles` rows whose `sitemaps.published_at` falls in 06:30-19:30 WIB that the homepage listed during the poll; `E2b PASS` or `E2b FAIL`, exiting 0. | | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src79_acceptance.py -q`

## Out of scope
- The fast lane itself (T3), and any change to `WartaEkonomiCrawler`, its sitemap branches or `CRAWLER_DICT`.
- Homepage or listing indexes for any other source; RSS.
- Page `published_at` for sitemap-undated sources (INVESTORID/EMITENNEWS): a T3 requirement.
- Re-deciding E2 for the other 7 sources.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)

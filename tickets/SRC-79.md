# SRC-79 (#587) -- WARTAEKONOMI: 2-day homepage listing freshness poll (E2b) before its homepage carries the fast lane's instant alerts
Status: in-qa (HELD AC3: the 12-07/12-08 polls; AC4: --verdict after the 12-09 19:00 crawl)
Held until: 2026-12-09 (AC3: the 12-07/12-08 polls; AC4: --verdict after the 12-09 19:00 crawl)
Round: 0 / 3
Red commit: 56b3cf2
Contract frozen: 2026-12-04

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given homepage HTML with `wartaekonomi.co.id/readNNNNNN/<slug>` links (repeated, plus non-article links), when `scripts/experiments/probe_homepage_freshness.py`'s `parse_homepage()` runs, then it returns each article link once, in the crawler's `_get_link` form, and no other link. | tests/unit/test_src79_acceptance.py::test_ac1_parse_homepage_returns_each_article_link_once_in_get_link_form | yes |
| AC2 | unit | Given per-day lags (first homepage sighting − the page's `datePublished`) and a coverage ratio, when `verdict()` runs, then: it returns `PASS` only if both days' p90 is <= 30.0 min **and** both days' coverage is >= 0.95; a day with n = 0 is `UNMEASURED` and fails; a page with no `datePublished` counts as unjoined, never as lag 0. | tests/unit/test_src79_acceptance.py::test_ac2_* (3 tests) | yes |
| AC3 | run: 2 | Given a Task Scheduler entry for 2 trading days (06:30-20:00 WIB, 300 s), then each day writes `reports/homepage_freshness_wartaekonomi_<date>.json` with every pass recorded. | Task "NewsAggregator SRC-79 homepage freshness" (12-07, 12-08 06:30 WIB); reports land then | no (pending 12-07/12-08) |
| AC4 | live: `venv\Scripts\python.exe scripts/experiments/probe_homepage_freshness.py --verdict` | Given both reports and prod (read-only), run after the second day's following 19:00 crawl, then it prints per day: n, p50, p90 and unjoined; coverage: the share of WARTAEKONOMI `articles` rows whose `sitemaps.published_at` falls in 06:30-19:30 WIB that the homepage listed during the poll; `E2b PASS` or `E2b FAIL`, exiting 0. | `--verdict` after the 12-09 19:00 crawl (smoke-run on scratch reports: exits 0) | no (pending) |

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
| N1 | 0 | NIT | -- | `day_result` drops lags > 24 h as `relisted_over_24h` (not in AC2) and keys `first_seen` by full link, so a slug edit re-sights an old id as new; both are printed/conservative, neither moves AC2's bar | rejected (nit) |

## QA round 0 (2026-12-05) -- HELD (AC3, AC4)
- Verify `ticket.py verify SRC-79`: 4 passed. `tests/unit`: 5080 passed, 6 skipped (exit 0). No DB code or migration changed (integration not required).
- Tampering: `git diff 56b3cf2..HEAD -- tests/unit/test_src79_acceptance.py` empty.
- AC1 / AC2: pass; 8/8 mutants killed in a scratch `git archive` copy (no dedup, no `?page=all`, any host, p90 `<`, coverage `>`, one day enough, undated = lag 0, n=0 passes); control 4 passed.
- AC3: Task "NewsAggregator SRC-79 homepage freshness" Ready, triggers 2026-12-07 and 2026-12-08 06:30, 14 h stop, runs `logs/src79_homepage_freshness.cmd` (`--poll --interval 300`). No report yet: waits on the two runs.
- AC4: waits on both reports and the 12-09 19:00 crawl.
- Out of scope: the diff touches only `probe_homepage_freshness.py`, EXPERIMENTS.md and this ledger (no crawler / `CRAWLER_DICT` change).

## Dev log (newest first, 1-3 lines per session)
- 2026-12-04: red 56b3cf2; `probe_homepage_freshness.py` (parse/verdict/poll/--verdict) green, Verify 4 passed, tests/unit 5074 passed 6 skipped. Task scheduled for 12-07/12-08 06:30 WIB; AC3/AC4 pending the poll (run --verdict after the 12-09 19:00 crawl: sitemap lag).

## QA check (2026-12-06, HEAD f34550c) -- HELD (AC3, AC4), round not consumed (rule 12)
- Verify: 4 passed. `tests/unit`: 5139 passed, 6 skipped (run once for the queue at 1fbf572). Tampering: `git diff 56b3cf2..HEAD -- tests/unit/test_src79_acceptance.py` empty; `probe_homepage_freshness.py` unchanged since round 0.
- AC3: Task "NewsAggregator SRC-79 homepage freshness" `Ready`, NextRunTime 2026-12-07 06:30, never run yet; no `reports/homepage_freshness_wartaekonomi_*.json`. AC4 waits on both reports and the 12-09 19:00 crawl.

## QA check (2026-12-08 00:3x WIB, HEAD 57087a7) -- HELD (AC3, AC4), round not consumed (rule 12)
- Verify: 4 passed. `tests/unit` 5172 passed, 6 skipped (queue run). Tampering: `git diff 56b3cf2..HEAD -- tests/unit/test_src79_acceptance.py` empty; `probe_homepage_freshness.py` unchanged since f34550c.
- AC3 day 1 of 2: the task ran 2026-12-07 06:30 (`LastTaskResult 0`). `reports/homepage_freshness_wartaekonomi_2026-12-07.json` has 162 passes recorded (06:30:02 to 19:55:12 WIB, 300 s apart; 162 is the full 06:30-20:00 window) and 272 items. 16 passes record a `ConnectionError` (15 between 06:40 and 11:20 WIB, plus the 19:55 pass); they are recorded, not dropped. Day 2 runs 2026-12-08 06:30.
- AC4: waits on the 12-08 report and `--verdict` after the 12-09 19:00 crawl. Held until stays 2026-12-09.

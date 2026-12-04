# SRC-76 (#574) -- ANTARANEWS: list every hard-news feed, not only the four ekonomi feeds; document why the index has no sitemap entries
Status: qa-passed (closed 2026-12-04)
Round: 1 / 3
Red commit: 32925cd
Contract frozen: 2026-12-04

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | live: `venv\Scripts\python.exe scripts/experiments/probe_branch_scope.py --website ANTARANEWS` | Given prod, when it runs, then every feed is printed with its HTTP status and item count, and an `EXPERIMENTS.md` entry records where the crawler's feed list comes from and why the index has no `<sitemap>` entries. | live probe 2026-12-04: exit 0, 62 feeds printed with status/items/newest date; EXPERIMENTS.md entry 2026-12-04 SRC-76 | yes |
| AC2 | unit | Given a fixture `AntaraNewsNetwork` with hard-news, soft and dead feeds, when `_get_branches` runs, then the key set is exactly the hard-news feeds, no soft or dead feed, and no key is a URL. | tests/unit/test_src76_acceptance.py::test_ac2_key_set_is_exactly_the_hard_news_feeds | yes |
| AC3 | live: `venv\Scripts\python.exe scripts/check_crawlers.py --website ANTARANEWS --sample-size 2` | Given prod, then exit 0, OK or FALLBACK, links listed >= 1, and the issue carries one row per feed (in/out + 3 sample titles). | check_crawlers 2026-12-04: exit 0, OK, 12 listed, 20 links, detail 2/2; feed table on #574 | yes |
| AC4 | run: 1 | Given the next scheduled crawl, then ANTARANEWS's `crawl_log` row is `completed` with `article_count` > 0, and the issue records its listed URLs per day. | 2026-12-04 19:00 WIB crawl: crawl_log 9191 sitemap completed (227 new), 9241 full_text completed (article_count 215); listed/day 11-27..12-04: 52, 62, 49, 66, 73, 82, 87, 154 | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src76_acceptance.py -q`

## Out of scope
- The filter, extraction cost or provider, the other SRC-34 sources, backfill, the site extractor.
- Replacing the feed mechanism with a sitemap, unless AC1 shows the feeds are unusable (then a new ticket).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 0 (held) | NIT | Out of scope ("the filter") | `importance_filter.py` adds `SOURCE_SOFT_LEAVES["ANTARANEWS"]` (CLAUDE.md SRC-50 mirror for `SOFT_BRANCH_DENY`; probe untouched; news-desk explainer feeds `politik`/`hukum`/`ekonomi`/`metro`/`dunia` stay in `NOT_NEWS_FEEDS` so `test_no_source_leaf_is_a_news_desk` and 18 `Ekonomi` gold rows are untouched) | noted |
| N2 | 0 (held) | NIT | AC3 | The #574 feed table has one row + 3 titles for all 12 kept feeds and groups the 50 excluded feeds into 6 summary rows; `test_antaranews_crawler.py` (SRC-13 legacy test, not acceptance file) was updated for the widened scope | noted |

## QA log
- 2026-12-04 QA round 1 on `c99f9db` -- **PASS**. Verify passes (SRC-75 2, SRC-76 1, SRC-77 3). `tests/unit`: 5070 passed, 6 skipped (244 s); no DB code or migration, so no `tests/integration`. Tampering against the red commit: empty. No crawler or filter change since the HELD pass on 4f3d678. AC1-AC3 were verified there and are not re-opened (rule 7). AC4 (`run: 1`): the 19:00 WIB crawl ran. `crawl_log` 9191 (sitemap) is `completed` with 227 new rows, and 9241 (full_text) is `completed` with `article_count` 215 (> 0). Listed URLs per posted_at day 11-27..12-04: 52 / 62 / 49 / 66 / 73 / 82 / 87 / 154. The run's new rows by day are 147 for 12-04 and 22/19 for 12-02/03 (`scripts/experiments/qa_2026-12-04/src75_77_ac4.py`, recorded on #574). PASS.
- 2026-12-04 QA pass on `4f3d678` (HELD AC4, round not consumed, rule 12): Verify (`ticket.py verify SRC-76`) 1 passed; `tests/unit` 5066 passed, 6 skipped (no DB code/migration, no integration run); tamper `git diff 32925cd..HEAD -- tests/unit/test_src76_acceptance.py` empty. AC1 live `probe_branch_scope.py --website ANTARANEWS` exit 0, prints all 62 feeds with HTTP status/item count/newest date/channel title (`n=12 soft=0 arch=0 crawl=12`, 0 URL keys), and `EXPERIMENTS.md` entry `2026-12-04 -- SRC-76 (#574)` documents `AntaraNewsNetwork` and why `/sitemap.xml` 404s. AC2 verified + 6/6 mutants killed in a clean `git archive HEAD` scratch copy (`ekonomi_only`, `no_dead_skip`, `no_not_news_skip`, `no_soft_skip`, `url_keyed_branch`, `antara_source_soft_empty`; control 1 passed). AC3 live `check_crawlers.py --website ANTARANEWS --sample-size 2` exit 0 (`ANTARANEWS OK`, 12/0 soft, 20 links, detail 2/2); all 12 live keys have `is_soft_branch=False` and `category_gate != "deny"`; feed table on #574. Out of scope clean. AC4 (`run: 1`) waits on `NewsAggregator Scheduled Crawl (evening)` at 2026-12-04 19:00 WIB (morning 07:00 crawl ran before `4f3d678` at 08:44 WIB).

## Dev log (newest first, 1-3 lines per session)
- 2026-12-04 dev r0: red 32925cd; every AntaraNewsNetwork feed keyed by its /rss/<slug>.xml slug; DEAD_FEEDS (404 + 20 frozen since early 2025), NOT_NEWS_FEEDS (politik/hukum/ekonomi/metro/dunia: explainer stream under news-desk names, which test_no_source_leaf_is_a_news_desk keeps out of SOURCE_SOFT_LEAVES), soft by vocabulary + SOURCE_SOFT_LEAVES[ANTARANEWS]. terkini/top-news added. 12 feeds listed.
  probe_branch_scope prints every feed for a FEED_LISTS source (AC1). test_antaranews_crawler's ekonomi-only assertion superseded (not a red test). AC4 waits on the next scheduled crawl.

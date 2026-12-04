# SRC-76 (#574) -- ANTARANEWS: list every hard-news feed, not only the four ekonomi feeds; document why the index has no sitemap entries
Status: in-qa
Round: 0 / 3
Red commit: 32925cd
Contract frozen: 2026-12-04

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | live: `venv\Scripts\python.exe scripts/experiments/probe_branch_scope.py --website ANTARANEWS` | Given prod, when it runs, then every feed is printed with its HTTP status and item count, and an `EXPERIMENTS.md` entry records where the crawler's feed list comes from and why the index has no `<sitemap>` entries. | live probe 2026-12-04: exit 0, 62 feeds printed with status/items/newest date; EXPERIMENTS.md entry 2026-12-04 SRC-76 | yes |
| AC2 | unit | Given a fixture `AntaraNewsNetwork` with hard-news, soft and dead feeds, when `_get_branches` runs, then the key set is exactly the hard-news feeds, no soft or dead feed, and no key is a URL. | tests/unit/test_src76_acceptance.py::test_ac2_key_set_is_exactly_the_hard_news_feeds | yes |
| AC3 | live: `venv\Scripts\python.exe scripts/check_crawlers.py --website ANTARANEWS --sample-size 2` | Given prod, then exit 0, OK or FALLBACK, links listed >= 1, and the issue carries one row per feed (in/out + 3 sample titles). | check_crawlers 2026-12-04: exit 0, OK, 12 listed, 20 links, detail 2/2; feed table on #574 | yes |
| AC4 | run: 1 | Given the next scheduled crawl, then ANTARANEWS's `crawl_log` row is `completed` with `article_count` > 0, and the issue records its listed URLs per day. | waits on the next scheduled crawl after the commit | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src76_acceptance.py -q`

## Out of scope
- The filter, extraction cost or provider, the other SRC-34 sources, backfill, the site extractor.
- Replacing the feed mechanism with a sitemap, unless AC1 shows the feeds are unusable (then a new ticket).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-04 dev r0: red 32925cd; every AntaraNewsNetwork feed keyed by its /rss/<slug>.xml slug; DEAD_FEEDS (404 + 20 frozen since early 2025), NOT_NEWS_FEEDS (politik/hukum/ekonomi/metro/dunia: explainer stream under news-desk names, which test_no_source_leaf_is_a_news_desk keeps out of SOURCE_SOFT_LEAVES), soft by vocabulary + SOURCE_SOFT_LEAVES[ANTARANEWS]. terkini/top-news added. 12 feeds listed.
  probe_branch_scope prints every feed for a FEED_LISTS source (AC1). test_antaranews_crawler's ekonomi-only assertion superseded (not a red test). AC4 waits on the next scheduled crawl.

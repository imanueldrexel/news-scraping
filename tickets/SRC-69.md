# SRC-69 (#567) -- LIPUTAN6: sitemap index now lists <section>/sitemap-news.xml; the branch pattern matches only the old sitemap.xml, so 0 branches parsed and the source is BROKEN since 2026-11-03
Status: qa-passed
Round: 1 / 3
Red commit: 9a68769
Contract frozen: 2026-12-02

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given an index with `.../bisnis/sitemap-news.xml`, `.../bisnis/sitemap-archive.xml` and `.../news/sitemap-news.xml`, when `_get_branches` runs, then it returns exactly `{"bisnis": "https://www.liputan6.com/bisnis/sitemap-news.xml"}` (no archive URL, no URL-keyed branch). | tests/unit/test_src69_acceptance.py::test_ac1_bisnis_news_sitemap_is_the_only_branch | yes |
| AC2 | unit | Given an index that lists only `<section>/sitemap-archive.xml` entries, when `_get_branches` runs, then it returns `{}`. | tests/unit/test_src69_acceptance.py::test_ac2_archive_only_index_has_no_branches | yes |
| AC3 | live: `venv\Scripts\python.exe scripts/check_crawlers.py --website LIPUTAN6 --sample-size 2` | Given prod, when it runs, then exit 0, LIPUTAN6 is OK or FALLBACK, links listed >= 1 and detail ok >= 1. | check_crawlers --website LIPUTAN6: OK, 172 listed, detail 2/2 | yes |
| AC4 | run: 1 | Given the next scheduled crawl after the fix, then its LIPUTAN6 `crawl_log` row is `completed` with `article_count` > 0 and no `SitemapIndexUnavailable`. | crawl_log 12-02 00:12 UTC: sitemap 172 completed; full_text 150 | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src69_acceptance.py -q`

## Out of scope
- Widening to the other hard-news sections (SRC-34 #124, SRC-39 #133); this restores the one section kept today.
- The body extractor, the article filter, the archive sitemaps and any backfill of the gap since 2026-11-03.
- The other BROKEN sources (MERDEKA, TIRTO, TEMPO, BISNIS, PIKIRANRAKYAT).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## QA log
### QA check 1 (2026-12-02, HEAD 6717a7a, red 9a68769) -- HELD (AC4), round not consumed (rule 12)
- Verify: 2 passed. `tests/unit`: 5030 passed, 6 skipped. No DB code or migration changed, so `tests/integration` not run.
- Tampering: `git diff 9a68769..HEAD -- tests/unit/test_src69_acceptance.py` is empty.
- AC1: requires only `bisnis/sitemap-news.xml` out of a mixed index. Ran it: returns exactly `{{"bisnis": ".../bisnis/sitemap-news.xml"}}`. Mutant (old `sitemap.xml$` pattern) -> AC1 red; mutant (any `sitemap-\w+.xml`) -> AC1 and AC2 red.
- AC2: archive-only index returns `{{}}` (mutant above turns it red).
- AC3: `check_crawlers.py --website LIPUTAN6 --sample-size 2` -> OK, bisnis listed 1/0 soft, 173 links, detail 2/2 (3896 ch).
- Out of scope: diff touches only the branch regex, the legacy fixture test (old 404 URL shape, not a red test) and the ledger.
- NIT: dev log does not mention `test_liputan6_crawler.py` fixture move in the ledger (it does in the issue comment).
- AC4 (run: 1) waits on the next scheduled crawl after the fix; ticket stays `status: ready-for-qa`.

### QA check 2 (2026-12-02, HEAD 9fed34e, red 9a68769) -- PASS, round 1 (HELD round was not consumed)
- AC4 (the check that was open): the first scheduled crawl after the fix (fix 06:31 WIB; run 07:12 WIB = 2026-12-02 00:12 UTC in `crawl_log`) wrote LIPUTAN6 `sitemap` row 8864 `completed`, `article_count` 172, `error_msg` None (no `SitemapIndexUnavailable`), then `full_text` row 8891 `completed`, 150. Before the fix the same rows were `completed` with 0 and the 22:30 health check said `BROKEN: no branches parsed`.
- Re-run at HEAD: Verify 2 passed; `tests/unit` 5030 passed, 6 skipped; `git diff 9a68769..HEAD -- tests/unit/test_src69_acceptance.py` empty; no newscrawler/tests/scripts change since 6717a7a. AC1-AC3 as in check 1 (mutants killed there).


## Dev log (newest first, 1-3 lines per session)
- 2026-12-04 (SRC-77 #575): test_ac1's expected set widened bisnis-only -> bisnis+news, because SRC-77 supersedes it; this AC scoped itself to 'the one section kept today' and left widening to SRC-34/39. The archive-exclusion and no-URL-key halves are unchanged.
- 2026-12-02 r1: branch pattern now `<section>/sitemap-news.xml`; legacy test_liputan6_crawler fixture moved to the live shape. AC2 passed pre-fix (guards over-matching archive). AC4 waits on the next scheduled crawl.

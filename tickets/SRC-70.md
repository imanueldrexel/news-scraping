# SRC-70 (#568) -- MERDEKA: sitemap index no longer lists /uang/sitemap.xml (one mixed /sitemap-news.xml plus section archives); 0 branches parsed, BROKEN since 2026-11-11
Status: ready-for-qa (HELD AC4)
Round: 1 / 3
Red commit: 7eaeb18
Contract frozen: 2026-12-02

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given the 2026-12-02 index shape (`/sitemap-news.xml` plus `<section>/sitemap-archive.xml` entries), when `_get_branches` runs, then it returns the news sitemap as a branch and no `sitemap-archive.xml` URL. | tests/unit/test_src70_acceptance.py::test_ac1_the_news_sitemap_is_a_branch_and_no_archive_is | yes |
| AC2 | unit | Given a `sitemap-news.xml` with `<url>` entries under `/uang/`, `/peristiwa/` and `/gaya/`, when it is scraped, then each stored row's category is its section name (`uang`, `peristiwa`, `gaya`), never a URL, and the `/gaya/` row is not stored (soft vertical, SRC-39). | tests/unit/test_src70_acceptance.py::test_ac2_rows_carry_their_section_and_the_soft_one_is_not_stored | yes |
| AC3 | live: `venv\Scripts\python.exe scripts/check_crawlers.py --website MERDEKA --sample-size 2` | Given prod, when it runs, then exit 0, MERDEKA is OK or FALLBACK, links listed >= 1 and detail ok >= 1. | check_crawlers --website MERDEKA: OK, 194 links, detail 2/2 | yes |
| AC4 | run: 1 | Given the next scheduled crawl after the fix, then its MERDEKA `crawl_log` row is `completed` with `article_count` > 0 and no `SitemapIndexUnavailable`. | | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src70_acceptance.py -q`

## Out of scope
- Crawling the `sitemap-archive.xml` files, and any backfill of the gap since 2026-11-11.
- Choosing which other hard-news sections to widen to beyond what the news sitemap lists (SRC-34 #124, SRC-39 #133).
- The body extractor and the article filter; the other BROKEN sources.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## QA log
### QA check 1 (2026-12-02, HEAD 6717a7a, red 7eaeb18) -- HELD (AC4), round not consumed (rule 12)
- Verify: 3 passed. `tests/unit`: 5030 passed, 6 skipped. No DB code or migration changed, so `tests/integration` not run.
- Tampering: `git diff 7eaeb18..HEAD -- tests/unit/test_src70_acceptance.py` is empty.
- AC1: `/sitemap-news.xml` is the one branch; no `sitemap-archive.xml`. Mutant (regex `.*sitemap-\w+.xml$`) -> AC1 red.
- AC2: rows carry their section (`uang`, `peristiwa`), `gaya` not stored. Mutant (per-URL drop disabled) -> AC2 red; mutant (`gaya` removed from `SOURCE_SOFT_LEAVES["MERDEKA"]`) -> both AC2 tests red.
- AC3: `check_crawlers.py --website MERDEKA --sample-size 2` -> OK, branch `news` listed 1/0 soft, 194 links, detail 2/2 (2870 ch).
- Per-URL drop checked on the live section set: sport, foto, gaya, artis dropped; peristiwa, uang, politik, trending, cek-fakta, sehat, teknologi, dunia kept.
- Out of scope: diff touches the MERDEKA crawler, one `SOURCE_SOFT_LEAVES` entry, the legacy fixture test, EXPERIMENTS.md and the ledger. No archive crawling.
- NIT: `/oto/` (hobby-automotive, SRC-39 soft) is not in the drop set; 1 of 208 URLs, no AC names it, the probe decides it. Needs a 3-title sample before any entry.
- AC4 (run: 1) waits on the next scheduled crawl after the fix; ticket stays `status: ready-for-qa`.


## Dev log (newest first, 1-3 lines per session)
- 2026-12-02 r1: one `news` branch = /sitemap-news.xml; MERDEKA.out_of_scope_reason drops soft sections; SOURCE_SOFT_LEAVES[MERDEKA]={gaya,artis} (3-title sample, EXPERIMENTS.md). trending left to the probe. AC4 waits on the next scheduled crawl.

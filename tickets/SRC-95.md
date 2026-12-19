# SRC-95 (#683) -- Restore article-page published_at on INVESTORID/EMITENNEWS/OKEZONE and fix :00:00 hour-rounding skew
Status: in-qa
Round: 0 / 3
Red commit: 0c92cc3
Contract frozen: 2026-12-19

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given saved HTML fixtures for `INVESTORID`, `EMITENNEWS`, and `OKEZONE` containing JSON-LD or meta timestamps, when `_fetch_news_details` runs, then `NewsDetailsDTO.published_at` returns tz-aware WIB timestamps matching fixtures to minute precision. | `TestAC1ArticlePagePublishedAt` (5 tests) | yes |
| AC2 | unit | Given sitemap + HTML fixtures for `DETIK`, `BLOOMBERGTECHNOZ`, `IDNFINANCIALS`, and `WARTAEKONOMI` where sitemap time ends in `:00:00` vs already-exact `HH:MM:SS`, when persisting via `sql_alchemy_sitemap_data_source.py`, then exact article timestamps overwrite `:00:00`-rounded values while already-exact non-null timestamps remain untouched (`SYS-114`). | `TestAC2ControlledOverwrite` (7 tests) | yes |
| AC3 | run: 2 | Given 2 scheduled crawls post-deploy, when auditing newly crawled `sitemaps.published_at` rows, then non-null coverage is `>= 90%` on `INVESTORID`, `EMITENNEWS`, and `OKEZONE`, and `:00:00` share is `< 5%` on the 4 repaired portals (well below `ADR-043`'s `> 10%` exclusion guard). | Awaits 2 scheduled crawls post-deploy | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src95_acceptance.py -q`

## Out of scope
- Backfilling historical `sitemaps.published_at` rows crawled prior to deploy.
- Bypassing Cloudflare on `TIRTO` (`#569`) or `TEMPO` (`#205`), or fixing `KUMPARAN` sitemap outages.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-19: Red commit `0c92cc3` (12/12 failed red); Dev commit `2298276` (`NewsDetailsDTO.published_at`, base JSON-LD/meta + EMITENNEWS `span.time-posted` parser, controlled `:00:00`/NULL overwrite guard in `SQLAlchemySitemapDataSource`, and `CrawlerServiceImpl` write-back wiring).
- 2026-12-19: Offline checks PASS: `ticket.py verify SRC-95` (12 passed), targeted regressions (75 passed), full `tests/unit` with `NEWSLETTER_FORMAT=v1` (6451 passed, 8 skipped, 0 failed). `check_crawlers.py` (7 portals) pre/post: `OK=7/7`.
- 2026-12-19: AC3 (`run: 2`) awaits 2 scheduled crawls post-deploy per `#683`.

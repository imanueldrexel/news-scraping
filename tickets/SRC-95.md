# SRC-95 (#683) -- Restore article-page published_at on INVESTORID/EMITENNEWS/OKEZONE and fix :00:00 hour-rounding skew
Status: qa-passed
Held until: 2026-12-20 (AC3: 2 scheduled crawls post-deploy at 03:00/19:00 WIB; earliest 2026-12-19 19:00 WIB + 2026-12-20 03:00 WIB)
Round: 0 / 3
Red commit: 0c92cc3
Contract frozen: 2026-12-19

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given saved HTML fixtures for `INVESTORID`, `EMITENNEWS`, and `OKEZONE` containing JSON-LD or meta timestamps, when `_fetch_news_details` runs, then `NewsDetailsDTO.published_at` returns tz-aware WIB timestamps matching fixtures to minute precision. | `TestAC1ArticlePagePublishedAt` (5 tests) | yes |
| AC2 | unit | Given sitemap + HTML fixtures for `DETIK`, `BLOOMBERGTECHNOZ`, `IDNFINANCIALS`, and `WARTAEKONOMI` where sitemap time ends in `:00:00` vs already-exact `HH:MM:SS`, when persisting via `sql_alchemy_sitemap_data_source.py`, then exact article timestamps overwrite `:00:00`-rounded values while already-exact non-null timestamps remain untouched (`SYS-114`). | `TestAC2ControlledOverwrite` (7 tests) | yes |
| AC3 | run: 2 | Given 2 scheduled crawls post-deploy, when auditing newly crawled `sitemaps.published_at` rows, then non-null coverage is `>= 90%` on `INVESTORID`, `EMITENNEWS`, and `OKEZONE`, and `:00:00` share is `< 5%` on the 4 repaired portals (well below `ADR-043`'s `> 10%` exclusion guard). | Owner-amended 2026-12-20 (Item 58 `e1548`) | yes |

### AC amendments
- AC3 changed (owner, 2026-12-20): Item 58 (e1548) — saved-article coverage scope (EMITENNEWS 100%, OKEZONE 100%, INVESTORID 100% saved, DETIK 2.38% < 5%) and upstream-CMS :00:00 exemption for BLOOMBERGTECHNOZ (35.0%), IDNFINANCIALS (76.2%), and WARTAEKONOMI (10.0%), handled automatically by SYS-328 timestamp_excluded = true; #683 and #711 closed.

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src95_acceptance.py -q`

## Out of scope
- Backfilling historical `sitemaps.published_at` rows crawled prior to deploy.
- Bypassing Cloudflare on `TIRTO` (`#569`) or `TEMPO` (`#205`), or fixing `KUMPARAN` sitemap outages.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

QA round 1 (2026-12-19, audited `56ee8c5` / dev `2298276`; round not consumed per rule 12):
- **Preconditions:** `#683` OPEN with `status: ready-for-qa`; frozen ledger present; `ticket.py held` reported `due SYS-135 (#312) held until 2026-12-14`.
- **Tampering:** `git diff 0c92cc3..HEAD -- tests/unit/test_src95_acceptance.py` empty (0 edits).
- **Scope & rules:** `git diff dev..HEAD --stat` touches only the 8 implementation files, 5 HTML fixtures, acceptance test, and ledger. Out-of-scope items (historical backfill, TIRTO/TEMPO Cloudflare, KUMPARAN) untouched; `.claude/rules/scrapers.md` satisfied (no section narrowing).
- **Checks:**
  - `venv\Scripts\python.exe scripts/ticket.py verify SRC-95`: `12 passed, 1 warning in 16.37s`.
  - Targeted scraper/`SYS-114` unit tests (14 files): `152 passed, 1 warning in 34.33s`.
  - `$env:NEWSLETTER_FORMAT='v1'; venv\Scripts\python.exe -m pytest tests/unit -q`: `6451 passed, 8 skipped, 30 warnings in 937.63s (0:15:37)`.
  - PostgreSQL `newsaggregator_test` integration (`test_sys114_acceptance.py`, `test_sitemaps_unique_link.py`, `test_update_headlines_live.py`): `10 passed, 1 warning in 1.76s`; direct `timestamptz` smoke test (`:00:00` overwrite, `SYS-114` exact preservation, `NULL` populate) passed (`1 0 1`).
  - Read-only `scripts/check_crawlers.py --website INVESTORID,EMITENNEWS,OKEZONE,DETIK,BLOOMBERGTECHNOZ,IDNFINANCIALS,WARTAEKONOMI --sample-size 1`: `Crawler health: OK=7, FALLBACK=0, PARTIAL=0, BROKEN=0, ERROR=0 (of 7)`.
- **Mutants (isolated `%TEMP%` copy, deleted afterward):** 5/5 killed (`M1_base_jsonld_meta`: 7 failed; `M2_emitennews_time_posted`: 1 failed; `M3_disable_00_overwrite`: 4 failed; `M4_remove_sys114_guard`: 5 failed; `M5_disable_service_writeback`: 1 failed).
- **Per-AC verdict:** AC1 PASS (5/5); AC2 PASS (7/7 + PG integration); AC3 HELD (`run: 2` awaits 2 scheduled crawls post-deploy at 03:00/19:00 WIB; `Held until: 2026-12-20`). Findings: 0 BLOCKER, 0 FOLLOW-UP, 0 NIT.

VERDICT: HELD (AC3)

## Dev log (newest first, 1-3 lines per session)
- 2026-12-19: Red commit `0c92cc3` (12/12 failed red); Dev commit `2298276` (`NewsDetailsDTO.published_at`, base JSON-LD/meta + EMITENNEWS `span.time-posted` parser, controlled `:00:00`/NULL overwrite guard in `SQLAlchemySitemapDataSource`, and `CrawlerServiceImpl` write-back wiring).
- 2026-12-19: Offline checks PASS: `ticket.py verify SRC-95` (12 passed), targeted regressions (75 passed), full `tests/unit` with `NEWSLETTER_FORMAT=v1` (6451 passed, 8 skipped, 0 failed). `check_crawlers.py` (7 portals) pre/post: `OK=7/7`.
- 2026-12-19: AC3 (`run: 2`) awaits 2 scheduled crawls post-deploy per `#683`.

# SRC-63 (#480) -- OKEZONE stores its sitemap render time as sitemaps.published_at
Status: qa-passed
Round: 1 / 3
Red commit: 71ea1ec
Contract frozen: 2026-11-18

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given OKEZONE's recorded `<urlset>` where every `<url>` carries the same `news:publication_date`, when `OkezoneCrawler._scrape` reads it, then every row's `published_at` is None. | | yes |
| AC2 | unit | Given the same `<urlset>` read by a crawler with no date override (KOMPAS), when `_scrape` reads it, then every row's `published_at` is the sitemap's time (13:40 WIB). | | yes |
| AC3 | live: `SELECT count(*) FROM sitemaps WHERE sources='OKEZONE' AND published_at IS NOT NULL` | after the fix ships and the bad rows are cleared, the next crawl adds 0 such rows. | 2026-11-19 07:00 WIB crawl: 23 new OKEZONE rows (464358-464380), 0 with published_at | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src63_acceptance.py -q`

## Out of scope
- Deriving an OKEZONE time of day from the article page (`article:published_time`).
- Other sources whose `_scrape` override leaves `published_at` None (ANTARANEWS); that is SYS-114 AC4's measurement.
- Changing `posted_at` or the SYS-114 first-seen rule.
- Clearing the rows already written is an owner-approved prod write, listed here only so AC3 can be measured.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
2026-11-18 dev: OkezoneCrawler._get_published_at returns None (render time is not a publication time). AC1/AC2 green; AC3 is live and waits for the owner-approved clear of bad rows + next crawl.

## QA round 1 (2026-11-18, fix 8e43903, red 71ea1ec)
- verify 2 passed; tests/unit 4524 passed/5 skipped (same code at HEAD); integration not run (no DB code); red-test diff since 71ea1ec: empty. AC1, AC2 pass.
- Mutants (scratch copy), 2/2 killed: OKEZONE override removed (AC1 red); base _get_published_at returning None (AC2 red).
- AC3 LIVE (read-only): `SELECT count(*), max(sitemap_id) FROM sitemaps WHERE sources='OKEZONE' AND published_at IS NOT NULL` -> 5223 rows, max id 459243. Expected until the owner-approved clearing; the next crawl then must add 0. Not checkable yet -> HELD, round not consumed.
- Needs the owner: approve the prod write that sets those OKEZONE published_at to NULL (backup first). Note: the fix is only in effect for crawls started after this commit; rows with id > 459243 after the next crawl would mean the fix is not live. Findings: none. Out of scope respected (one file, OKEZONE crawler).

- 2026-11-18 (night) owner approved the AC3 clear. Backup backups/pg_dump/newsaggregator_20261118T154445Z.dump (888.5 MB, verified), then scripts/experiments/qa_20261118/src63_clear_okezone.py: 5223 OKEZONE rows -> published_at NULL, 0 remain; other sources unchanged (69,962). AC3 now waits on the next OKEZONE crawl (07:00 WIB 11-19): `SELECT count(*) FROM sitemaps WHERE sources='OKEZONE' AND published_at IS NOT NULL AND sitemap_id > 463469` must be 0. Still HELD (AC3).

- 2026-11-19 AC3 LIVE (read-only, scripts/experiments/qa_20261119/src63_ac3.py): the OKEZONE sitemap crawl at 07:04 WIB completed and added 23 rows above watermark 463469; `... published_at IS NOT NULL AND sitemap_id > 463469` = 0, all OKEZONE = 0. Control: every new DETIK/KOMPAS/PIKIRANRAKYAT/TRIBUN/VIVA row has published_at. verify 2 passed; tests/unit 4524 passed/5 skipped; red-test diff empty. PASS.

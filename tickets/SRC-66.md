# SRC-66 (#547) -- DETIK sitemaps label WIB wall-clock as +00:00: published_at is 7 h late and evening articles get the next day's posted_at
Status: qa-passed
Round: 1 / 3
Red commit: 38935d8
Contract frozen: 2026-11-30

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a DETIK sitemap entry `2026-11-29T22:04:00+00:00`, when the DETIK crawler scrapes it, then `published_at` == 2026-11-29T15:04:00Z and `posted_at` == 20261129. | tests/unit/test_src66_acceptance.py::test_ac1_detik_plus_zero_label_is_read_as_wib | yes |
| AC2 | unit | Given the same entry with an explicit `+07:00` offset, or a `+00:00` entry from any other crawler, when it is scraped, then the stated offset is honoured unchanged. | tests/unit/test_src66_acceptance.py::test_ac2_detik_explicit_plus_seven_is_unchanged, tests/unit/test_src66_acceptance.py::test_ac2_another_crawlers_plus_zero_is_honoured | yes |
| AC3 | live: `venv\Scripts\python.exe scripts/repair_detik_published_at.py` | Given the prod DB, when the script runs without `--apply`, then it prints the DETIK rows it would shift by -7 h (`sitemaps.published_at`, `sitemaps.posted_at`, `articles.meta_data.posted_at`) and writes nothing. With `--apply` (after an owner-approved `backup_db.py`), a re-run prints 0. | `scripts/repair_detik_published_at.py` dry run printed 20,565 / 5,548 / 3,576 rows, nothing written; --apply awaits owner-approved backup | yes (QA r1: re-run prints 0 after crawl_log 8675; apply path 6/6 mutants killed on the test DB) |
| AC4 | live: SQL | Given the repaired DB, when QA runs `select round(100.0*avg((published_at at time zone 'UTC' > last_crawl_attempt)::int),1) from sitemaps where sources='DETIK' and last_crawl_attempt is not null`, then the value is 0.0. And for rows published after 17:00 WIB, `to_char(published_at at time zone 'Asia/Jakarta','YYYYMMDD')::int = posted_at` holds for 100%. | after --apply: first query 0.0; second query 6844/6844 = 100% | yes (QA r1) |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src66_acceptance.py -q`

## Out of scope
- FAISS docstore `posted_at` of the shifted DETIK chunks. Follow-up with the existing `scripts/repair_faiss_posted_at.py` (SYS-91) after AC3.
- IDNTIMES' 1.3% future-dated rows: a separate probe and ticket if confirmed.
- Any fleet-wide change to `parse_published_at`.
- Re-running newsletters or timelines for past days.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| SRC-68 #556 | 1 | FOLLOW-UP | (Out of scope) | `scripts/repair_faiss_posted_at.py --all-mismatches` dry run: NEWS_L1 3,576 / NEWS_L2 24,603 DETIK documents keep the next day's `posted_at` | filed, does not block |

## Dev log (newest first, 1-3 lines per session)
- 2026-11-30 round 0: red 38935d8 (AC1 failed on assertion: 05:04 WIB next day; AC2 guards passed). DetikCrawler reads a `+00:00` news:publication_date as WIB for both timestamp and published_at. New scripts/repair_detik_published_at.py (cutoff sitemap_id 516772, apply logged in crawl_log); dry run 20,565/5,548/3,576, projected AC4 0.0%. Verify 3 passed; tests/unit 5001 passed, 6 skipped. 35,275 entity_mentions.posted_at stay stale: follow-up ticket.

## QA check 1 (2026-11-30 22:30 WIB, HEAD 7c5e996, impl 8231386, red 38935d8) -- HELD (AC3, AC4), round not consumed (rule 12)
- Verify: 3 passed (RC=0); `tests/unit`: 5001 passed, 6 skipped, 0 failed. No migration or app DB code changed (one new script), integration not run.
- Red-test diff (`git diff 38935d8..HEAD -- tests/unit/test_src66_acceptance.py`): empty.
- AC1 `2026-11-29T22:04:00+00:00` -> `published_at` 15:04Z, `posted_at` 20261129: passed. AC2 explicit `+07:00` unchanged and KOMPAS `+00:00` honoured (22:04Z, 20261130): passed. Mutants (scratch copy): no relabel, published_at ignores relabel, timestamp ignores relabel, relabel leaked into the base crawler all killed (1 red each); relabelling any offset survived (NIT: tests use `+07:00`, which is identical after the relabel).
- AC3 (LIVE): `scripts/repair_detik_published_at.py` dry run on prod: 20,565 / 5,548 / 3,576 rows, 5 samples (e.g. 514234: 17:00Z -> 10:00Z, posted_at 20261201 -> 20261130), 0 `repair_published_at` rows in `crawl_log` before and after: wrote nothing. **`--apply` on prod waits for the owner's `backup_db.py`.**
- Apply path exercised on `newsaggregator_test` (`scripts/experiments/qa_20261130/qa_src66_apply_on_test_db.py`, 5 seeded rows, cleaned up): mislabelled DETIK row shifted (22:04Z -> 15:04Z, posted_at 20261130 -> 20261129, article meta_data 20261130 -> 20261129); morning row shifted with posted_at unchanged; KOMPAS row, NULL `published_at` row and a row past the cutoff untouched; re-run and re-`--apply` print `0 DETIK rows to shift: applied by crawl_log 39`; one `crawl_log` row.
- Scope evidence on prod: DETIK's UTC hour-of-day of `published_at` is 23-49% in 17-23 in every month from 2024-11 to 2026-11 (KOMPAS/CNBC/BISNIS 5.3%), so the mislabel spans the whole history the script shifts; max DETIK `sitemap_id` is the cutoff 516772 (0 rows after it) and no sitemap crawl is running on old code.
- AC4 (LIVE): the SQL reads **32.7** now; it needs the repaired DB. The dry run projects 0.0%.
- Out of scope respected (diff: `detik_crawler.py`, the new script, EXPERIMENTS, ledger); the stale `entity_mentions.posted_at` is already SRC-67 (#555).

## QA check 2 (2026-11-30 22:07 WIB, HEAD 2786fa8, impl 8231386, red 38935d8) -- HELD (AC3, AC4), round not consumed (rule 12)
- Nothing to re-check but the live state: the SRC-66 files (`detik_crawler.py`, the repair script, the acceptance test) are unchanged since check 1; Verify 3 passed.
- AC3/AC4: no `repair_published_at` row in `crawl_log`, AC4's first query still reads **32.7**; 0 DETIK rows past the cutoff 516772. The owner's `backup_db.py` + `--apply` has not run. After it: re-run the script (expect `0 DETIK rows to shift`), AC4's two queries, one mutant on the apply path.

## QA round 1 (2026-11-30 22:35 WIB, HEAD 0596cec, impl 8231386, red 38935d8) -- PASS
- The owner applied the repair: backup `newsaggregator_20261130T150522Z.dump` (1,087,729,815 bytes, 22:05 WIB), then `repair_detik_published_at.py --apply` = `crawl_log` 8675 (2026-11-30 15:10 UTC): `shifted 20565 DETIK sitemaps (<= 516772) by -7 h; 3576 articles' meta_data.posted_at reset`.
- Verify: 3 passed (RC=0); `tests/unit`: 5004 passed, 6 skipped, 0 failed. No migration or application DB code changed (scripts only), integration not run. Red-test diff (`git diff 38935d8..HEAD -- tests/unit/test_src66_acceptance.py`): empty; SRC-66 code unchanged since check 1.
- AC1/AC2 stay passed (check 1; 4/5 mutants killed there, survivor NIT).
- AC3 (LIVE): the re-run prints `0 DETIK rows to shift: applied by crawl_log 8675 at 2026-11-30 15:10:10.816000`; exactly one `repair_published_at` row. The apply path on `newsaggregator_test` (`scripts/experiments/qa_20261130/qa_src66_apply_on_test_db.py`, now asserting the expected end state): shift +7 h instead of -7 h, no `crawl_log` row (a re-run would shift again), source filter dropped (KOMPAS shifted), cutoff dropped (a post-fix row shifted), articles not updated, sitemaps' `posted_at` not updated: 6/6 killed.
- AC4 (LIVE): first query **0.0** (was 32.7). Second query, DETIK rows published from 17:00 WIB: 6844 of 6844 have the WIB date = `posted_at` (100.00%); over every DETIK row with `published_at`, 0 of 20,565 mismatch; `articles.meta_data.posted_at` vs `sitemaps.posted_at`: 0 of 51,274 mismatch. The UTC hour-of-day share of November rows moved from 33% (17-23) / 2.9% (0-4) to 8.2% / 26.2% (control sources 5.3% / 25.8%). 0 DETIK rows past the cutoff yet, so the fixed crawler's rows are checked by AC1.
- Out of scope respected. Follow-up SRC-68 #556 filed (FAISS docstore dates, named in Out of scope, nobody had filed it).

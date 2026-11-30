# SRC-66 (#547) -- DETIK sitemaps label WIB wall-clock as +00:00: published_at is 7 h late and evening articles get the next day's posted_at
Status: in-qa
Round: 0 / 3
Red commit: 38935d8
Contract frozen: 2026-11-30

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a DETIK sitemap entry `2026-11-29T22:04:00+00:00`, when the DETIK crawler scrapes it, then `published_at` == 2026-11-29T15:04:00Z and `posted_at` == 20261129. | tests/unit/test_src66_acceptance.py::test_ac1_detik_plus_zero_label_is_read_as_wib | yes |
| AC2 | unit | Given the same entry with an explicit `+07:00` offset, or a `+00:00` entry from any other crawler, when it is scraped, then the stated offset is honoured unchanged. | tests/unit/test_src66_acceptance.py::test_ac2_detik_explicit_plus_seven_is_unchanged, tests/unit/test_src66_acceptance.py::test_ac2_another_crawlers_plus_zero_is_honoured | yes |
| AC3 | live: `venv\Scripts\python.exe scripts/repair_detik_published_at.py` | Given the prod DB, when the script runs without `--apply`, then it prints the DETIK rows it would shift by -7 h (`sitemaps.published_at`, `sitemaps.posted_at`, `articles.meta_data.posted_at`) and writes nothing. With `--apply` (after an owner-approved `backup_db.py`), a re-run prints 0. | `scripts/repair_detik_published_at.py` dry run printed 20,565 / 5,548 / 3,576 rows, nothing written; --apply awaits owner-approved backup | no (apply pending) |
| AC4 | live: SQL | Given the repaired DB, when QA runs `select round(100.0*avg((published_at at time zone 'UTC' > last_crawl_attempt)::int),1) from sitemaps where sources='DETIK' and last_crawl_attempt is not null`, then the value is 0.0. And for rows published after 17:00 WIB, `to_char(published_at at time zone 'Asia/Jakarta','YYYYMMDD')::int = posted_at` holds for 100%. | projected by the dry run: 0.0%; measured after --apply | no (apply pending) |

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

## Dev log (newest first, 1-3 lines per session)
- 2026-11-30 round 0: red 38935d8 (AC1 failed on assertion: 05:04 WIB next day; AC2 guards passed). DetikCrawler reads a `+00:00` news:publication_date as WIB for both timestamp and published_at. New scripts/repair_detik_published_at.py (cutoff sitemap_id 516772, apply logged in crawl_log); dry run 20,565/5,548/3,576, projected AC4 0.0%. Verify 3 passed; tests/unit 5001 passed, 6 skipped. 35,275 entity_mentions.posted_at stay stale: follow-up ticket.

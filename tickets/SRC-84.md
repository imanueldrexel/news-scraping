# SRC-84 (#651) -- RRI: register rri.co.id -- 36 top-level section sitemaps (26 kept); 5,814 per-station copies and /en/ never listed
Status: HELD (AC4)
Held until: 2026-12-17 (AC4: full 36-source fleet full_text completion on next scheduled crawl 2026-12-17 07:00 WIB; RRI sitemap + full_text passed, but 2026-12-16 19:00 WIB run was terminated by Task Scheduler PT4H / 0x41306 mid-MERDEKA leaving 24/32 other sources incomplete in full_text)
Round: 0 / 3
Red commit: 72d8490
Contract frozen: 2026-12-16

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a saved copy of the 5,886-child index, when `_get_branches` then `drop_soft_branches` run, then: 36 keys are listed and the 26 above are kept; the 10 named leaves are dropped as soft; 0 keys contain a station segment, `sitemap_web` or `/en/`, and no key is a URL; RRI is in `WebsiteName`, `URL`, `CRAWLER_DICT`, `__main__.HEALTHY` and `OUTLET_NAMES`, and `validate_website_name("RRI")` returns it. | tests/unit/test_src84_acceptance.py::test_ac1_* (5) | yes |
| AC2 | unit | Given saved article pages (nasional, internasional, ekonomi/bisnis), when the crawler extracts them, then: the body starts with the lede, with no date, "Pusat Pemberitaan" or "Poin Utama" lines; the body ends before "Kata Kunci"; `_get_reporter_from_text` returns ["Aditya Prabowo"], with no editor; `published_at` equals the sitemap instant, at +07:00. | tests/unit/test_src84_acceptance.py::test_ac2_* (10) | yes |
| AC3 | live: `venv\Scripts\python.exe scripts/check_crawlers.py --website RRI --sample-size 3` | Given prod after the merge, then the status is OK or FALLBACK, branches=36, soft_branches=10, links listed > 0 and all 3 samples have text. `scripts/experiments/probe_branch_scope.py --website RRI --fail-on-url-keys` exits 0 with no URL-KEYS. | post-merge on dev `9b91d0e9` (2026-12-16 10:22 WIB): `RRI            OK       bisnis       36/10       50     3     3/3 (3172ch)    3.0` (`extractors=['site','site','site']`, `out_of_scope=0`, `cascaded=0`); probe exit 0 (`36 branches listed, 10 dropped as soft, 0 dropped as archive, 26 crawled, 0 keyed by URL`) | yes |
| AC4 | run: 1 | Given the first scheduled crawl after the merge, then RRI's `crawl_log` row is `completed` with `article_count` > 0, and every other source's row keeps its previous status. | first scheduled crawl after the merge | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src84_acceptance.py tests/unit/test_website_name_validation.py -q`

## Out of scope
- The 87 station desks (`<station>/<section>`) and the `/en/` edition; Keeping or dropping the mixed leaves by name; Audio and streaming pages; Backfill.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 (held) | NIT | AC3 wording | `scripts/check_crawlers.py:279-280` reports `branches=36, soft_branches=10` (36 listed, 10 soft, 26 crawled); frozen AC3 says `branches=26, soft_branches=10` (owner's call; frozen AC3 untouched). | noted |
| N2 | 1 (held) | NIT | AC2 mutation | Temp-copy mutation testing killed 7/9; 2 defensive guards (`M5_keep_noncontent`, `M6_no_kata_kunci_stop`) survived because `.noncontent` has no `_BODY_TAGS` children and `Kata Kunci` is outside `#body-berita` in the 3 fixtures. | noted |

Post-merge live AC3 QA (2026-12-16 10:22 WIB, independent audit on `dev` `9b91d0e9583c24ae95f82437621b04a038cd4bb9`; round not consumed per rule 12): 0 blockers, 0 follow-ups, 0 new nits. `repo_rules.check_all('.')`: `[]`; `ticket.py verify SRC-84`: `29 passed, 1 warning in 13.57s` (rc 0); tamper diff (`72d8490..HEAD -- tests/unit/test_src84_acceptance.py`): empty; `NEWS_L1/` and `NEWS_L2/` absent. Live `check_crawlers.py --website RRI --sample-size 3`: `RRI OK bisnis 36/10 50 3 3/3 (3172ch) 3.0` (`extractors=['site', 'site', 'site']`, `out_of_scope=0`, `cascaded=0`, rc 0); `probe_branch_scope.py --website RRI --fail-on-url-keys`: rc 0 (`36 branches listed, 10 dropped as soft, 0 dropped as archive, 26 crawled, 0 keyed by URL`; soft: `advertorial, hiburan, hobi, kuliner, olimpik, otosport, piala-dunia-2026, sepak-bola, sudut-pandang, wisata`). AC3 PASS. Holding solely for AC4 (`run: 1`, 2026-12-16 19:00 WIB scheduled crawl).

VERDICT: HELD (AC4)

Post-merge AC4 QA check (2026-12-16 21:21 WIB, independent audit on `dev` `6f9ecc64e218ae06a126ff55be3c4b4710798cc8`; round not consumed per rule 12): tonight's `2026-12-16 19:00 WIB` scheduled crawl (`logs/scheduled_crawl_2026-12-16_1908.log`, PID 6140 / worker 42820) is still in progress at `[sitemap 27/36] PIKIRANRAKYAT` (projected `full_text` 6,886s not yet started). `repo_rules.check_all('.')`: `[]`; combined Wave 2 pytest: `67 passed, 1 warning in 59.26s` (rc 0); tamper diff (`72d8490..HEAD -- tests/unit/test_src84_acceptance.py`): empty. `RRI` has not yet been reached in Phase 1 (`sitemap`, queued next at 28/36 after `PIKIRANRAKYAT`) or Phase 2 (`full_text`, queued 3rd); 0 `crawl_log`, `sitemaps`, and `articles` rows so far. Fleet status check pending completion (note: `KUMPARAN` `sitemap` `failed` `SSLError` matches pre-existing 07:00 WIB baseline). Holding on AC4 until the scheduled crawl finishes.

VERDICT: HELD (AC4)

Final Wave 2 AC4 QA audit (2026-12-17 00:20 WIB, independent audit on `dev` `6c6b9cd7e0ed1d1e48a7fe33377e08a7fc8dccb4`; round not consumed per rule 12): 0 blockers, 0 follow-ups, 0 new nits. `repo_rules.py check_all`: exit 0; tamper diff (`72d8490..HEAD -- tests/unit/test_src84_acceptance.py`): empty; combined Wave 2 pytest: `67 passed, 1 warning in 33.48s` (rc 0). `RRI` scheduled-crawl evidence (`logs/scheduled_crawl_2026-12-16_1908.log` + read-only PostgreSQL): Phase 1 (`sitemap`, `log_id=11003`) `completed` (`21:24:00..21:25:02 WIB`, 62s, `article_count=1206`, 0 errors; 1,206 distinct links across 25 active kept sections, 0 null `published_at`, 0 `/en/` or 10-soft-branch leaks); Phase 2 (`full_text`, `log_id=11014`) `completed` (`21:52:08..22:08:56 WIB`, 1,008s, SYS-139 soft deadline: 4/10 batches, 600 pending for next run, `article_count=352`); `articles` = 352 (`internasional` 49, `nataru` 49, `nasional` 47, `regional` 45, `bisnis` 43, `keuangan` 29, `hukum` 26, `makro` 21, + 11 other kept sections), length 864–9,098ch (avg 2,779ch, p50 2,617.5ch), 0 short `<200ch`, 352/352 clean writers, 0 repeated headlines / `Pusat Pemberitaan` / `Poin Utama` / `Kata Kunci` footer / cookie-wall leaks. Fleet-wide status preservation: Phase 1 `sitemap` preserved 32/32 pre-existing sources (35 `completed`, 1 `KUMPARAN` pre-existing `SSLError` `failed`), but Phase 2 `full_text` was terminated by Windows Task Scheduler at `PT4H` (`22:59:54 WIB`, `0x41306`) mid-`MERDEKA` (`log_id=11024` left `started`), leaving 24/32 pre-existing sources incomplete in `full_text` (all 4 Wave 2 + 8 pre-existing sources before kill `completed`). Operational timeout (not a `SRC-84` defect), so 0 blockers; holding on AC4 until a full 36-source scheduled crawl completes (`2026-12-17 07:00 WIB`).

VERDICT: HELD (AC4)

## Dev log (newest first, 1-3 lines per session)
- 2026-12-16 AC3 wording, owner's call (only the owner changes an AC): `scripts/check_crawlers.py` reports LISTED/SOFT (`len(raw_branches)`), printing `36/10` (`branches=36, soft_branches=10`; 36 - 10 = 26 crawled). Frozen AC3 says `branches=26, soft_branches=10`, which cannot be printed while AC1 lists 36 keys and drops 10 as soft.
- 2026-12-16 live branch AC3 dry-run at 20bd762: `RRI            OK       bisnis       36/10       50     3     3/3 (3023ch)    2.9` (`Crawler health: OK=1, FALLBACK=0, PARTIAL=0, BROKEN=0, ERROR=0 (of 1)`); `probe_branch_scope.py --website RRI --fail-on-url-keys` exit 0 (`fleet: 36 branches listed, 10 dropped as soft, 0 dropped as archive, 26 crawled, 0 keyed by URL`).
- 2026-12-16 dev handoff: red `72d8490`, dev `20bd762`. Site extractor (`#body-berita`, skipping `.noncontent`) yields clean lede-to-end bodies without chrome (`PRIMARY_EXTRACTOR = "site"`). `ticket.py verify SRC-84`: `29 passed, 1 warning in 19.05s` (rc 0); `repo_rules.check_all('.')`: `[]`; unit batch (`test_website_name_validation.py`, `test_repo_hygiene.py`, `test_run_lock.py`, `test_primary_extractor.py`): `94 passed, 1 warning in 23.42s`.

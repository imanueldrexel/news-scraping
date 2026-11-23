# SRC-47 (#157) -- OKEZONE: articles on soft hosts (bola, sports, women, celebrity) listed through kept feeds are stored under the feed's name and reach the probe
Status: closed (qa-passed)
Round: 1 / 3
Red commit: e1cc8c1
Contract frozen: 2026-11-21

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given an OKEZONE entry listed under `www/news` whose `<loc>` host is `bola.okezone.com` (and likewise `sports`, `women`, `celebrity`), when `_scrape` reads it, then its `category` is the host label and `category_gate(category, "OKEZONE")` returns `deny`. | tests/unit/test_src47_acceptance.py::test_ac1_soft_host_entry_is_stored_under_its_host_and_denied | yes (QA 11-21, mutant killed) |
| AC2 | unit | Given entries under the same branch on `news.okezone.com`, `economy.okezone.com` and `www.okezone.com`, when they are read, then their `category` is the branch name, as it is today. | tests/unit/test_src47_acceptance.py::test_ac2_news_hosts_keep_the_branch_name | yes (QA 11-21, mutant killed) |
| AC3 changed (owner, 2026-11-23) | live: `venv\Scripts\python.exe scripts/experiments/qa_20261123/src47_ac3_replay.py` | Given every OKEZONE sitemap row already stored with a link on a `bola`, `sports`, `women` or `celebrity` host, when the fix's category code (`_get_branch_name_from_url`) and `category_gate(category, \"OKEZONE\")` are replayed on its link, then each gets its host label and `deny` (a denied row is settled `rejected_filter` before it is fetched, SYS-50), and the script prints `PASS` and exits 0. **AC3 changed (owner, 2026-11-23): was the first scheduled crawl that lists such a URL (none in 5 runs; the listing rate is 0.7%).** | QA 11-23: PASS: 575 soft-host rows, 575 with the host label and deny (bola 132, celebrity 165, sports 121, women 157); fix-reverted mutant -> 0 of 575, exit 1 | yes (QA 11-23 LIVE, read-only) |
| AC4 | live: `venv\Scripts\python.exe scripts/check_crawlers.py --website OKEZONE --sample-size 2` | Given the change, when the check runs, then OKEZONE is healthy. | check_crawlers.py --website OKEZONE: exit 0, STALE (sampled branch economy/inspirasibisnis 11 days old; same at HEAD on 11-19/20/21 -> OPS-52 #493) | yes (QA 11-21 LIVE: exit 0, STALE not in UNHEALTHY; STALE since 11-18, before the change) |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src47_acceptance.py -q`

## Out of scope
- `foto` / `video` hosts (61 URLs): `category_gate` leaves them to the probe, and galleries are decided by measuring the body (SRC-45). After this ticket OKEZONE is at about 2.7%.
- IDXCHANNEL `idxc-live` (SRC-64); DETIK, SINDONEWS and BERITASATU (under 5% on 2026-10-06).
- Re-settling or deleting OKEZONE rows already stored or saved.
- A fleet-wide URL-section rule (the `foto-1` trap, comment of 2026-09-23).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | - | NIT | - | mutant `category_gate(host)` without the source survives AC1/AC2: equivalent today (bola/sports/women/celebrity are in the global vocabulary; OKEZONE has no SOURCE_SOFT_LEAVES) | open |
| N2 | - | NIT | - | OKEZONE now reports `derives_category_from_url() is True`, so `test_no_exception_is_denied_at_category_level` skips it and `repair_stale_branch_categories.py` would accept it; its SOFT_BRANCH_EXCEPTIONS is empty, so nothing is lost today | open |

## Dev log (newest first, 1-3 lines per session)
- 2026-11-21 dev: ac68af9 `OkezoneCrawler._get_branch_name_from_url` returns the host label only when `category_gate(host, "OKEZONE")` denies it, else None (branch name kept). Verify 7 passed; tests/unit 4585 passed, 4 failed = SRC-42's parked red tests. AC4 STALE is pre-existing (OPS-52 #493).

## QA check 2 (2026-11-21 17:0x WIB, HEAD 43081c4, red e1cc8c1) -- HELD (AC3), round not consumed (rule 12)
- verify 7 passed; tests/unit 4613 passed, 6 skipped, 4 failed (same 4 SRC-42 parked red tests). Red-test diff since e1cc8c1: empty.
- AC3: last OKEZONE crawl_log rows are the 11-21 07:00 run (sitemap 7315 at 00:04 UTC, full_text 7342); no OKEZONE sitemap row on bola|sports|women|celebrity hosts since. Still the empty set; waits for the 19:00 run or later.

## QA pre-check (2026-11-21, HEAD 758d455, red e1cc8c1) -- HELD, round not consumed (rule 12)
- verify 7 passed; tests/unit 4610 passed, 6 skipped, 4 failed (all SRC-42's parked red tests from 1bdc785, not a regression).
- red-test diff since e1cc8c1: empty.
- Mutants in a scratch copy of newscrawler/: M1 fix reverted -> AC1 4 red; M2 host label always -> AC2 3 red; M3 gate without source -> survives (N1).
- AC4 LIVE: check_crawlers --website OKEZONE --sample-size 2 -> exit 0, STALE (economy/inspirasibisnis 11 days), LISTED/SOFT 49/24, detail 2/2. Reading tested: healthy = not in check_crawlers.UNHEALTHY (exit 0). STALE in crawler_health 11-18..11-21, before ac68af9; tracked by OPS-52 #493.
- Diff vs Out of scope: one file (okezone_crawler.py); no foto/video rule, no fleet rule, no re-settling. Holds.
- AC3 waits on the first scheduled crawl after ac68af9.

## QA check 3 (2026-11-21 19:3x WIB, HEAD 424b314, red e1cc8c1) -- HELD (AC3), round not consumed (rule 12)
- verify 7 passed; tests/unit 4621 passed, 6 skipped, 0 failed (SRC-42's red tests are green since c9db945). Red-test diff since e1cc8c1: empty.
- AC3: the 19:00 run's OKEZONE listing (crawl_log 7371, sitemap_id 475992-476044) stored 53 rows: ototekno 15, economy 15, news 21, edukasi 2; 0 on bola|sports|women|celebrity hosts. Still the empty set; waits for the 11-22 07:00 run or a later one that lists at least one.

## QA check 4 (2026-11-22 16:xx WIB, HEAD fb5bac5, red e1cc8c1) -- HELD (AC3), round not consumed (rule 12)
- verify 7 passed; tests/unit 4634 passed, 6 skipped, 2 failed (test_repo_hygiene FileNotFoundError on HANDOFF_*.md deleted uncommitted in the working tree; not this diff). Red-test diff since e1cc8c1: empty.
- AC3: the 11-22 07:00 run's OKEZONE listing (crawl_log 7456, sitemap_id 477527-477570) stored 44 rows: news/megapolitan 20, news/nasional 10, economy/hotissue 9, news/nusantara 3, edukasi/kampus 2; 0 on bola|sports|women|celebrity hosts. Still the empty set after 3 runs. The last soft-host row stored is from 2026-11-19 (posted_at 20261119, sitemap_id <= 469245; 575 such rows before the merge), so the kept feeds may have stopped carrying them: if more runs list none, the owner decides whether AC3 can be met.

## QA check 5 (2026-11-23 14:xx WIB, HEAD 9ea9c03, red e1cc8c1) -- HELD (AC3), round not consumed (rule 12)
- verify 7 passed; tests/unit 4653 passed, 6 skipped, 2 failed (test_repo_hygiene FileNotFoundError on the HANDOFF_*.md deleted uncommitted in the working tree; not this diff). Red-test diff since e1cc8c1: empty. Code unchanged since check 4.
- AC3: the 11-22 19:00 run (crawl_log 7512, 45 rows) and the 11-23 07:00 run (7598, 18 rows) stored 63 OKEZONE rows (sitemap_id 479503-480957): news/* 38, economy/* 15, ototekno/* 6, edukasi 2, muslim 2; 0 on bola|sports|women|celebrity hosts. Empty set after 5 runs. The owner's time-box runs through the 11-28 19:00 run, then the owner chooses an AC3 change to a live read-only proxy or a waiver.

## QA round 1 (2026-11-23 evening, HEAD 54d61ba, red e1cc8c1) -- PASS
- AC3 changed (owner, 2026-11-23, ADR-035): the run-based AC (empty set after 5 runs) became a read-only replay, `scripts/experiments/qa_20261123/src47_ac3_replay.py`: PASS, 575 of 575 stored soft-host rows get their host label and deny; with the fix reverted (scratch copy) 0 of 575, exit 1. The pre-fetch deny -> rejected_filter step is SYS-50's, covered by tests/unit/test_sitemap_terminal_state.py.
- AC1, AC2: verify 7 passed, red-test diff empty, mutants killed 11-21, code unchanged since. AC4: LIVE 11-21 holds (code unchanged; not re-run against the live site).
- tests/unit 4653 passed, 6 skipped, 2 failed (test_repo_hygiene, uncommitted HANDOFF_*.md deletions). N1, N2 stay NITs.

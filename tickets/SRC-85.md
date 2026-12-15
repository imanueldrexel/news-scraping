# SRC-85 (#652) -- BLOOMBERGTECHNOZ: register bloombergtechnoz.com -- news/longform/referensi/green kept, z_zone + infografis denied
Status: qa-passed
Round: 2 / 3 (2026-12-15 final AC4 check: PASS)
Red commit: 61caa8b
Contract frozen: 2026-12-15

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a saved copy of the 11-child index, when `_get_branches` then `drop_soft_branches` run, then: the listed keys are `{news, green, referensi, z_zone, longform, foto, video, infografis}`; the kept keys are exactly `{news, green, referensi, longform}`; `web`, `images` and `tag` are never keys, and no key is a URL; BLOOMBERGTECHNOZ is in `WebsiteName`, `URL`, `CRAWLER_DICT`, `__main__.HEALTHY` and `OUTLET_NAMES`, and `validate_website_name` returns it. | tests/unit/test_src85_acceptance.py::test_ac1_* (4 tests) | yes |
| AC2 | unit | Given 2 saved `detail-news` pages and 1 `longform` page, when the crawler extracts them, then: the body starts with the lede, with no author or date line and no "Bloomberg Technoz, Jakarta -" prefix; `_get_reporter_from_text` returns ["Nadjwa Dwi Yulianita"] for the first page and [] for the "Redaksi" page; `published_at` equals the sitemap instant, at +07:00. | tests/unit/test_src85_acceptance.py::test_ac2_* (3 tests) | yes |
| AC3 | live: `venv\Scripts\python.exe scripts/check_crawlers.py --website BLOOMBERGTECHNOZ --sample-size 3` | Given prod after the merge, then the status is OK or FALLBACK, branches=8, soft_branches=4, links listed > 0 and all 3 samples have text. `scripts/experiments/probe_branch_scope.py --website BLOOMBERGTECHNOZ --fail-on-url-keys` exits 0. | Dev pre-merge 12-15: OK, news, 100 links, 3/3; probe rc 0 (4 crawled, 0 URL keys). See AC3 note below | yes (QA post-merge, dev 35433e1) |
| AC4 | run: 1 | Given the first scheduled crawl after the merge, then BLOOMBERGTECHNOZ's `crawl_log` row is `completed` with `article_count` > 0, and every other source's row keeps its previous status. | waits for the first scheduled crawl after the merge | yes (QA 2026-12-15, 19:00 WIB crawl) |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src85_acceptance.py tests/unit/test_website_name_validation.py -q`

## Out of scope
- Paywalled Bloomberg terminal content; The `video`, `foto` and `infografis` media pages; Retiring the stale `green` and `referensi` leaves; Backfill; The ticker news lane (ADR-037).

## AC3 note (dev, 2026-12-15, not a change to the AC -- owner's call)
AC3 says `branches=4, soft_branches=4`. `check_crawlers.py` reports `branches` = every listed key, soft ones included (`crawler_health` JSON: `"branches": 8, "soft_branches": 4`; table `LISTED/SOFT 8/4`), and AC1 requires 8 listed keys, so `branches=4` cannot occur. The 4 crawled branches are what `probe_branch_scope.py` prints under `crawl`.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| B1 #658 | 1 | BLOCKER | LOSS | `venv\Scripts\python.exe -m pytest tests/qa/qa_20261215/test_qa_src85_longform_pages.py -q` -> 1 failed, 1 passed (control). Live: 3 old-layout longforms store page 1 of 4-7 only, as a success | verified (round 2, 2f4b7e7); #658 closed |
| F1 SRC-91 #659 | 1 | FOLLOW-UP | -- | `test_qa_src85_followups.py::test_a_three_author_wire_byline_is_not_body_text` fails, one-author control passes; live `detail-news/130638` (1 of 30 sampled) | filed |
| F2 SRC-92 #660 | 1 | FOLLOW-UP | -- | `test_qa_src85_followups.py::test_an_old_layout_longform_body_starts_with_the_lede` fails, control passes; 4 of 9 `longform` entries start with headline + dateline | filed; its repro passes at e6ecc8c |
| F3 SRC-93 #661 | 2 | FOLLOW-UP | -- | `test_qa_src85_chapter_widgets.py::test_a_timeline_and_a_list_inside_a_chapter_are_body_text` fails, control passes; live `panas-bumi` `page02.php`: 8 timeline paragraphs and a 7-item list absent (1 of 9 `longform` entries; unchanged since 9378d72) | filed |
| N1 | 1 | NIT | AC2 | mutant B2 (no `box-baca` filter) survives: 3 related headlines enter the nadjwa body and no test goes red (the test looks only for the words "Baca Juga"); HEAD is correct | noted |
| N2 | 1 | NIT | -- | `scripts/backfill_missing_articles.py` `DEFAULT_WEBSITES` gains the source although Backfill is out of scope; it only extends the manual script's default list, no backfill runs | noted |
| N3 | 1 | NIT | -- | the team byline "Tim Riset Bloomberg Technoz" is stored as reporter; no AC names it | noted |
| N4 | 2 | NIT | -- | mutant M12 (`pagging` removed from `_NOT_BODY`) survives: no test puts a pager inside a body container; HEAD is correct | noted |

## QA final AC4 -- PASS, 2026-12-15, audited 8dd52b8 (dev, nothing pushed)

Run source: `logs/scheduled_crawl_2026-12-15_1900.log` (19:00-20:21 WIB, `SUMMARY: 32 sources`, 31 crawled, TEMPO skipped by SRC-56) and read-only `crawl_log` (UTC rows started 12:0x-13:2x). No source or test edited; no database write; `:8000` untouched.
- AC4: `BLOOMBERGTECHNOZ` `crawl_log` sitemap 251 / full_text 187; both rows `completed`, `article_count` 187 > 0. Log: attempted=251 extracted=251; first article saved under `news`, `longform`, `referensi`, `green` (as expected, 4 kept branches); no 429 or error lines.
- Every other source keeps its previous status: all 30 other crawled sources have the same status as in their previous run (29 `completed` on both rows) (2026-12-15 00:xx UTC / 07:03 WIB). KUMPARAN `sitemap` `failed` (`sitemap index did not load: SSLError after 3 retries`) is pre-existing: it failed at 00:07 UTC too. TEMPO skipped (SRC-56), pre-existing.
- Checks at 8dd52b8: `ticket.py verify SRC-85` all green (counts in the report), `repo_rules.check_all('.') == []`. AC1-AC3 pass (ledger above); no open blocker.

VERDICT: PASS

## Dev log (newest first, 1-3 lines per session)
- 2026-12-15 dev, B1 #658 fixed in 2f4b7e7: `article.details` selector + numbered `?page=N` chain; every page or nothing. Live: 9/9 longforms, 0 paragraphs missing against each page fetched separately (1,653/1,565/5,205 -> 22,180/18,164/13,871 chars). QA repro passes; 5 dev tests added (red first).
- 2026-12-15 dev verification: ticket.py verify 25 passed; tests/unit 5888 passed, 6 skipped; repo_rules []; probe rc 0; red test unchanged since 61caa8b. Side effect: old-layout bodies now start at the lede, so #660's repro passes (ticket left open); #659's still fails (not touched).
- 2026-12-15 dev: red 61caa8b, fix 9378d72 (branch imanueldrexel/src-85-bloombergtechnoz, not pushed or merged). Beyond the ACs: articles are paginated (`?page=all` ignored), so `_load_page` joins every page (tests/unit/test_bloombergtechnoz_crawler.py and test_guard_*). First crawl lists 251 entries, incl. 42 `green` (2023) and 100 `referensi` (up to 2026-02-25).
- 2026-12-15 dev verification on 9378d72: ticket.py verify 25 passed; tests/unit 5883 passed, 6 skipped; repo_rules []; red test file unchanged since 61caa8b.

## QA round 1 (2026-12-15, audited ee52e47, red 61caa8b) -- BLOCKED (1)
- Verify `ticket.py verify SRC-85`: 25 passed. `tests/unit`: 5883 passed, 6 skipped. `repo_rules.check_all('.')` (`newscrawler/tools/repo_rules.py`): []. No DB code or migration changed, so no integration run. Tampering: `git diff 61caa8b..HEAD -- tests/unit/test_src85_acceptance.py` is empty.
- AC1 PASS: 4 tests green; mutants A1-A11 (web/images/tag listed, URL keys, z_zone/infografis kept, deny set ignored, HEALTHY, OUTLET_NAMES, CRAWLER_DICT, index URL) each turn an AC1 test red.
- AC2 PASS: 3 tests green; mutants B1, B3-B9 (dateline, site extractor, Redaksi, reporter, published_at missing/UTC, longform body, pull-quote divs) each turn an AC2 test red; B2 -> N1.
- Beyond the ACs (page join): mutants C1-C10 each turn a guard test red. Live sample, 55 entries through list -> extract: 0 failed, 0 cut where the pager is `pager__next`/"Selanjutnya" (news 30/30 joined 2 pages); old-layout longforms -> B1, F2.
- AC3 not judged (needs the merge). Pre-merge from a `git archive ee52e47` copy: check_crawlers `OK news 8/4 100 links 3/3 (1631ch)`, probe `--fail-on-url-keys` rc 0 (4 crawled). `branches` reads 8, not the AC's 4: owner's wording decision, see the AC3 note.
- AC4 not judged: waits for the first scheduled crawl after the merge.
- Out of scope: no paywall, media-page, stale-leaf or ticker-lane change (N2 for the backfill list).

## QA round 2 (2026-12-15, audited e6ecc8c, fix 2f4b7e7) -- HELD (AC3, AC4)
- Verify `ticket.py verify SRC-85`: 25 passed. `tests/unit`: 5888 passed, 6 skipped. `repo_rules.check_all('.')`: [] (needs `newscrawler/tools` on `sys.path`; a bare `import repo_rules` at the root raises ModuleNotFoundError). No DB code or migration changed. Tampering: `git diff 61caa8b..HEAD -- tests/unit/test_src85_acceptance.py` is empty.
- B1 #658 verified. QA repro and control pass; with the f85bb08 crawler the repro and 5 dev tests fail (6 failed, 7 passed). Mutants of the fix, scratch copy: 13 of 14 red (ignored `?page=N`, failed or bodiless later page accepted, unknown layout accepted, page cap cut, pages appended as siblings, only page 2 read); M12 -> N4.
- Live, read-only, no DB: 37 entries (news 12, referensi 8, green 8, longform 9) through list -> extract, against every page found by link URL, not by the crawler's pager or selectors. 0 failed fetches; every page found was fetched. Old-layout longforms 4/4, 4/4 and 7/7 pages, 0 missing paragraphs (13,871 / 18,164 / 22,180 chars). The one article with missing prose is `panas-bumi` -> F3 (not class (d): all 3 pages are stored, a widget inside one page is not extracted).
- Regression, pre-merge AC3 from a `git archive e6ecc8c` copy: check_crawlers `OK news 8/4 100 links 3/3 (1631ch)`, probe `--fail-on-url-keys` rc 0 (4 crawled, 0 URL keys).
- AC3 held: needs the merge; `branches` still reads 8, not 4 (owner's wording call, see the AC3 note). AC4 held: first scheduled crawl after the merge.

## QA post-merge AC3 -- HELD (AC4), 2026-12-15, audited 35433e1

Round not consumed (rule 12). No source or test edited; no database write; :8000 and Qdrant untouched. Audited dev 35433e1 (merged). Offline: no conflict markers, acceptance tamper diff empty, `ticket.py verify` 25 passed, `repo_rules.check_all('.') == []`, NEWS_L1/NEWS_L2 absent, tree clean.
- AC3 on dev with the owner-amended counts (#652 reads branches=8, soft_branches=4): `BLOOMBERGTECHNOZ OK news 8/4 links 100 DTOs 3 detail 3/3 (4105ch)`, soft dropped = foto, infografis, video, z_zone; probe exit 0 (`8 listed, 4 soft, 4 crawled, 0 keyed by URL`).
- AC4 HELD: first scheduled crawl after the merge (tonight 19:00 WIB). Held until: 2026-12-15.

VERDICT: HELD (AC4)

# SRC-81 (#648) -- METROTVNEWS: register metrotvnews.com -- nasional/internasional/ekonomi leaves, play + mtvn-corner denied, read/news aggregates skipped
Status: HELD (AC4)
Held until: 2026-12-17 (AC4: full 36-source fleet full_text completion on next scheduled crawl 2026-12-17 07:00 WIB; METROTVNEWS sitemap + full_text passed, but 2026-12-16 19:00 WIB run was terminated by Task Scheduler PT4H / 0x41306 mid-MERDEKA leaving 24/32 other sources incomplete in full_text)
Round: 0 / 3
Red commit: 3af3b31
Contract frozen: 2026-12-16

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a saved copy of the 7-child index, when `_get_branches` then `drop_soft_branches` run, then: the kept keys are exactly `{nasional, internasional, ekonomi}`; `play` and `mtvn-corner` are dropped as soft; `read` and `news` are never keys, and no key is a URL; METROTVNEWS is in `WebsiteName`, `URL`, `CRAWLER_DICT`, `__main__.HEALTHY` and `newsletter_copy.OUTLET_NAMES`, and `validate_website_name("METROTVNEWS")` returns it. | tests/unit/test_src81_acceptance.py::test_ac1_* (4) | yes |
| AC2 | unit | Given saved article HTML from each kept leaf and a saved leaf sitemap, when the crawler extracts them, then: the body starts with the lede: no caption, no repeated headline, no "• <date>" line; `_get_reporter_from_text` returns the `div#author` name without parentheses; `published_at` equals the sitemap instant, at +07:00. | tests/unit/test_src81_acceptance.py::test_ac2_* (9) | yes |
| AC3 | live: `venv\Scripts\python.exe scripts/check_crawlers.py --website METROTVNEWS --sample-size 3` | Given prod after the merge, then the status is OK or FALLBACK, branches=5, soft_branches=2, links listed > 0 and all 3 samples have text. `scripts/experiments/probe_branch_scope.py --website METROTVNEWS --fail-on-url-keys` exits 0 with no URL-KEYS. | post-merge on dev `9b91d0e9` (2026-12-16 10:23 WIB): `METROTVNEWS    OK       ekonomi      5/2         186    3     3/3 (2928ch)    3.0` (`extractors=['site','site','site']`, `out_of_scope=0`, `cascaded=0`); probe exit 0 (`5 branches listed, 2 dropped as soft, 0 dropped as archive, 3 crawled, 0 keyed by URL`) | yes |
| AC4 | run: 1 | Given the first scheduled crawl after the merge, then METROTVNEWS's `crawl_log` row is `completed` with `article_count` > 0, and every other source's row keeps its previous status. | first scheduled crawl after merge | no |
| AC5 | owner | Given that robots.txt blocks GPTBot, OpenAI, CCBot and ChatGPT-User by name but allows `*`, the owner decides whether to onboard metrotvnews.com before `status: ready-for-dev` is applied. | #648 owner comment (Orca Item 31 e624/e778) | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src81_acceptance.py tests/unit/test_website_name_validation.py -q`

## Out of scope
- Cross-source dedup with MEDIAINDONESIA (about 1% overlap measured); The `/play/` video desk; English items; Backfill beyond the sitemap window; The SYS-37 probe threshold; Any anti-bot measure.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | none | AC3 wording watchout (owner-only amendment): `scripts/check_crawlers.py` reports `branches=len(raw_branches)=5, soft_branches=2` (5 - 2 = 3 crawled), whereas frozen AC3 text says `branches=3, soft_branches=2`. Frozen AC3 left untouched. | noted |

## QA audit 1 (2026-12-16, pre-merge offline, audited 4425cd8) -- VERDICT: HELD (AC3, AC4)

Round not consumed (rule 12). No source or acceptance test edited. No database write; `:8000` untouched.
- Tamper diff `3af3b31..HEAD -- tests/unit/test_src81_acceptance.py`: empty.
- `ticket.py verify SRC-81`: `27 passed, 1 warning in 47.66s` (rc 0).
- `repo_rules.check_all('.')`: `[]` (rc 0).
- Unit batch (`test_website_name_validation.py`, `test_repo_hygiene.py`, `test_run_lock.py`, `test_primary_extractor.py`): `94 passed, 1 warning in 35.56s` (rc 0); related module batch (`test_importance_filter.py`, `test_newsletter_copy.py`, `test_crawler_base.py`, `test_soft_branch_drop.py`, `test_check_crawlers.py`): `546 passed, 7 skipped, 4 warnings in 50.95s` (rc 0). No DB code or migration changed, so `tests/integration` not run.
- Mutation testing (8 mutants in temporary copy under `$env:TEMP`, cleaned up): `8 / 8` killed (aggregates kept, URL branch key, empty soft deny, missing HEALTHY, missing OUTLET_NAMES, no noise decompose, body chrome leak, author parens kept).
- AC1 (`yes`), AC2 (`yes`), AC5 (`yes`, owner comment on `#648` Orca Item 31 e624/e778) pass; Out of scope respected.
- AC3 (live post-merge; note N1 on `branches=5, soft_branches=2` vs frozen `branches=3, soft_branches=2`) and AC4 (`run: 1` first scheduled crawl post-merge) held.

VERDICT: HELD (AC3, AC4)

## Post-merge live AC3 QA (2026-12-16 10:23 WIB, independent audit on `dev` `9b91d0e9583c24ae95f82437621b04a038cd4bb9`) -- VERDICT: HELD (AC4)

Round not consumed (rule 12). 0 blockers, 0 follow-ups, 0 new nits.
- `repo_rules.check_all('.')`: `[]`; `ticket.py verify SRC-81`: `27 passed, 1 warning in 27.81s` (rc 0); tamper diff (`3af3b31..HEAD -- tests/unit/test_src81_acceptance.py`): empty; `NEWS_L1/` and `NEWS_L2/` absent.
- Live `check_crawlers.py --website METROTVNEWS --sample-size 3`: `METROTVNEWS OK ekonomi 5/2 186 3 3/3 (2928ch) 3.0` (`extractors=['site', 'site', 'site']`, `out_of_scope=0`, `cascaded=0`, rc 0).
- Live `probe_branch_scope.py --website METROTVNEWS --fail-on-url-keys`: rc 0 (`5 branches listed, 2 dropped as soft, 0 dropped as archive, 3 crawled, 0 keyed by URL`; soft: `mtvn-corner, play`).
- AC3 PASS. Holding solely for AC4 (`run: 1`, 2026-12-16 19:00 WIB scheduled crawl).

VERDICT: HELD (AC4)

## Post-merge AC4 QA check (2026-12-16 21:21 WIB, independent audit on `dev` `6f9ecc64e218ae06a126ff55be3c4b4710798cc8`) -- VERDICT: HELD (AC4)

Round not consumed (rule 12): tonight's `2026-12-16 19:00 WIB` scheduled crawl (`logs/scheduled_crawl_2026-12-16_1908.log`, PID 6140 / worker 42820) is still in progress at `[sitemap 27/36] PIKIRANRAKYAT` (projected `full_text` 6,886s not yet started).
- Regression/hygiene at `6f9ecc6`: `repo_rules.check_all('.')`: `[]`; combined Wave 2 pytest (`test_src81/83/84/89_acceptance.py` + `test_website_name_validation.py`): `67 passed, 1 warning in 59.26s` (rc 0); tamper diff (`3af3b31..HEAD -- tests/unit/test_src81_acceptance.py`): empty.
- Phase 1 (`sitemap`) evidence (read-only DB + log): `crawl_log` `log_id=11000` `completed` (`2026-12-16 21:16:47..21:17:04 WIB`, 17s), `article_count=664`, 0 errors; dropped 2 soft branches (`mtvn-corner, play`); 186 undated entries skipped cleanly; `sitemaps` rows = 664 (`nasional` 389, `ekonomi` 177, `internasional` 98), 0 duplicate links, 0 null `published_at`, 0 `/play/` or `mtvn-corner` or denied-category leaks.
- Phase 2 (`full_text`) & fleet check: `articles` rows = 0 (`full_text` not yet started; `METROTVNEWS` is queued 2nd in Phase 2); 10 Phase-1 sources and all 36 Phase-2 sources still pending (note: `KUMPARAN` `sitemap` `failed` `SSLError` matches pre-existing 07:00 WIB baseline).
- Cannot mark AC4 PASS until Phase 2 `full_text` completes with `article_count > 0`, saved article body quality is verified, and the full scheduled run finishes.

VERDICT: HELD (AC4)

## Final Wave 2 AC4 QA audit (2026-12-17 00:20 WIB, independent audit on `dev` `6c6b9cd7e0ed1d1e48a7fe33377e08a7fc8dccb4`) -- VERDICT: HELD (AC4)

Round not consumed (rule 12). 0 blockers, 0 follow-ups, 0 new nits.
- Regression/hygiene at `6c6b9cd7`: `repo_rules.py check_all`: exit 0 (no violations); tamper diff (`3af3b31..HEAD -- tests/unit/test_src81_acceptance.py`): empty; combined Wave 2 pytest (`test_src81/83/84/89_acceptance.py` + `test_website_name_validation.py`): `67 passed, 1 warning in 33.48s` (rc 0).
- `METROTVNEWS` scheduled-crawl evidence (`logs/scheduled_crawl_2026-12-16_1908.log` + read-only PostgreSQL):
  - Phase 1 (`sitemap`, `log_id=11000`): `completed` (`2026-12-16 21:16:47..21:17:04 WIB`, 17s), `article_count=664`, 0 errors; `sitemaps` = 664 (664 distinct, 0 null `published_at`; `nasional` 389, `ekonomi` 177, `internasional` 98), 0 `/play/` / `mtvn-corner` / `read` / `news` leaks.
  - Phase 2 (`full_text`, `log_id=11013`): `completed` (`2026-12-16 21:36:22..21:52:08 WIB`, 946s, SYS-139 soft deadline: 4/10 batches, 396 pending for next run), `article_count=239`; `articles` = 239 (`nasional` 148, `ekonomi` 60, `internasional` 31), length 1,029–9,493ch (avg 2,589ch, p50 2,326ch), 0 short `<200ch`, 239/239 clean writers (0 parens), 0 repeated headlines / bullet-dates / cookie walls.
- Fleet-wide status preservation (reason for HELD):
  - Phase 1 (`sitemap`): 35/36 `completed`, 1/36 `failed` (`KUMPARAN` `SSLError`, matching 07:00 WIB & 12-15 19:00 WIB baseline) -> 32/32 pre-existing sources preserved status.
  - Phase 2 (`full_text`): Windows Task Scheduler terminated `NewsAggregator Scheduled Crawl (evening)` at its `PT4H` limit (`22:59:54 WIB`, `0x41306`) during `[full_text 13/36] MERDEKA`, leaving `MERDEKA` (`log_id=11024`) in `status='started'` (`finished_at=NULL`) and 23/32 pre-existing sources without a `full_text` row (all 4 Wave 2 + 8 pre-existing sources that ran before termination `completed`).
  - Operational timeout (not a `SRC-81` defect), so 0 blockers; however AC4's second clause ("every other source's row keeps its previous status") cannot be signed off until a full 36-source scheduled crawl completes (`2026-12-17 07:00 WIB`).

VERDICT: HELD (AC4)

## Dev log (newest first, 1-3 lines per session)
- 2026-12-16 AC3 wording watchout (owner-only amendment): `check_crawlers.py` reports total listed branches (`kept + soft`) as `branches=`, printing `LISTED/SOFT = 5/2` (`branches=5, soft_branches=2`, 5 - 2 = 3 crawled) while frozen AC3 text says `branches=3, soft_branches=2`. Left AC3 text untouched for owner amendment.
- 2026-12-16 health (branch live AC3 dry-run): `METROTVNEWS OK ekonomi 5/2 183 3 3/3 (4871ch) 3.6` (`Crawler health: OK=1, FALLBACK=0, PARTIAL=0, BROKEN=0, ERROR=0 (of 1)`); `probe_branch_scope.py --website METROTVNEWS --fail-on-url-keys` exit 0 (`fleet: 5 branches listed, 2 dropped as soft, 0 dropped as archive, 3 crawled, 0 keyed by URL`).
- 2026-12-16 dev & handoff at 878dc41 (red 3af3b31): `ticket.py verify SRC-81` -> `27 passed, 1 warning in 27.44s` (rc 0); `repo_rules.check_all('.')` -> `[]`; unit batch (`test_website_name_validation.py`, `test_repo_hygiene.py`, `test_run_lock.py`, `test_primary_extractor.py`) -> `94 passed, 1 warning in 21.91s` (rc 0). Site extractor (`div.news-text, div.news-content`) keeps `PRIMARY_EXTRACTOR = "site"` with no changes to `test_primary_extractor.py`.

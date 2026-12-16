# SRC-89 (#656) -- FORTUNEIDN: register fortuneidn.com -- 7 sections; c-timmy robot leaf denied and its -00-k4c38- pages skipped in market
Status: HELD (AC4)
Held until: 2026-12-16 (AC4: completion of in-flight 2026-12-16 19:00 WIB scheduled crawl -- sitemap ok, full_text pending)
Round: 0 / 3 (the 2026-12-16 round-1 check ended HELD on AC3, AC4, so the round is not consumed: rule 12)
Red commit: ed4991d
Contract frozen: 2026-12-16

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a saved copy of the 30-child index, when `_get_branches` then `drop_soft_branches` run, then: the listed keys are the 9 `sitemap-news` sections and the kept keys are exactly `{news, business, market, finance, tech, luxury, sharia}`; `english` and `c-timmy` are dropped as soft; no `-web`, `-image`, `polls`, `post`, `categories` or `tag` child is a key, and no key is a URL; FORTUNEIDN is in `WebsiteName`, `URL`, `CRAWLER_DICT`, `__main__.HEALTHY` and `OUTLET_NAMES`, and `validate_website_name` returns it. | tests/unit/test_src89_acceptance.py::test_ac1_* (4) | yes |
| AC2 | unit | Given a saved `market` sitemap and 3 saved article pages (news, finance, luxury), when the crawler lists and extracts them, then: `out_of_scope_reason` is set for the 8 `-00-k4c38-` URLs and None for the other 6; `_get_reporter_from_text` returns ["Ekarina"] with no trailing " ."; `published_at` equals the sitemap instant, at +07:00; the body has no repeated headline. | tests/unit/test_src89_acceptance.py::test_ac2_* (12) | yes |
| AC3 | live: `venv\Scripts\python.exe scripts/check_crawlers.py --website FORTUNEIDN --sample-size 3` | Given prod after the merge, then the status is OK or FALLBACK, branches=9, soft_branches=2, links listed > 0, all 3 samples have text and no sampled URL contains `-00-k4c38-`. `scripts/experiments/probe_branch_scope.py --website FORTUNEIDN --fail-on-url-keys` exits 0. | post-merge on dev `9b91d0e9` (2026-12-16 10:22 WIB): `FORTUNEIDN     OK       finance      9/2         13     3     3/3 (3117ch)    2.3` (`extractors=['site','site','site']`, `out_of_scope=0`, `cascaded=0`, 0/3 sampled URLs contain `-00-k4c38-`; `market` filtered 23 robot URLs, 0 kept with `-00-k4c38-`); probe exit 0 (`9 branches listed, 2 dropped as soft, 0 dropped as archive, 7 crawled, 0 keyed by URL`) | yes |
| AC4 | run: 1 | Given the first scheduled crawl after the merge, then FORTUNEIDN's `crawl_log` row is `completed` with `article_count` > 0, and every other source's row keeps its previous status. | first scheduled crawl after the merge | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src89_acceptance.py tests/unit/test_website_name_validation.py -q`

## Out of scope
- The English edition; `polls`; Any other IDN Media property; Ticker-price pages as a data source (ADR-037); Backfill.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| — | 1 (HELD) | — | — | Zero blockers, zero follow-ups, zero nits. Offline AC1 & AC2 pass (verify 30 passed; unit batch 462 passed, 7 skipped; repo_rules `[]`; tamper diff empty; 7/7 mutants killed in isolated temp copy). AC3 & AC4 held pending owner merge to `dev` and first scheduled crawl. Owner wording note (non-blocking, frozen AC3 untouched): `check_crawlers.py` reports `branches=9, soft_branches=2` (total listed vs soft-dropped; 7 crawled), whereas frozen AC3 states `branches=7, soft_branches=2`. | verified |

Post-merge live AC3 QA (2026-12-16 10:22 WIB, independent audit on `dev` `9b91d0e9583c24ae95f82437621b04a038cd4bb9`; round not consumed per rule 12): 0 blockers, 0 follow-ups, 0 nits. `repo_rules.check_all('.')`: `[]`; `ticket.py verify SRC-89`: `30 passed, 1 warning in 12.25s` (rc 0); tamper diff (`ed4991d..HEAD -- tests/unit/test_src89_acceptance.py`): empty; `NEWS_L1/` and `NEWS_L2/` absent. Live `check_crawlers.py --website FORTUNEIDN --sample-size 3`: `FORTUNEIDN OK finance 9/2 13 3 3/3 (3117ch) 2.3` (`extractors=['site', 'site', 'site']`, `out_of_scope=0`, `cascaded=0`, rc 0); 0/3 sampled URLs on `finance` contain `-00-k4c38-` (and on `market`, 23/38 robot URLs filtered via `out_of_scope_reason`, 0/15 kept contain `-00-k4c38-`); `probe_branch_scope.py --website FORTUNEIDN --fail-on-url-keys`: rc 0 (`9 branches listed, 2 dropped as soft, 0 dropped as archive, 7 crawled, 0 keyed by URL`; soft: `c-timmy, english`). AC3 PASS. Holding solely for AC4 (`run: 1`, 2026-12-16 19:00 WIB scheduled crawl).

VERDICT: HELD (AC4)

Post-merge AC4 QA check (2026-12-16 21:21 WIB, independent audit on `dev` `6f9ecc64e218ae06a126ff55be3c4b4710798cc8`; round not consumed per rule 12): tonight's `2026-12-16 19:00 WIB` scheduled crawl (`logs/scheduled_crawl_2026-12-16_1908.log`, PID 6140 / worker 42820) is still in progress at `[sitemap 27/36] PIKIRANRAKYAT` (projected `full_text` 6,886s not yet started). `repo_rules.check_all('.')`: `[]`; combined Wave 2 pytest: `67 passed, 1 warning in 59.26s` (rc 0); tamper diff (`ed4991d..HEAD -- tests/unit/test_src89_acceptance.py`): empty. Phase 1 (`sitemap`) evidence (read-only DB + log): `crawl_log` `log_id=10984` `completed` (`2026-12-16 20:34:44..20:34:51 WIB`, 7s), `article_count=110`, 0 fatal errors; dropped 2 soft branches (`c-timmy, english`); filtered 24 out-of-scope robot URLs (`timmy si robot (AI-generated market summary)`); `sitemaps` rows = 110 (`news` 31, `business` 30, `market` 19, `finance` 17, `tech` 7, `luxury` 6), 0 duplicate links, 0 null `published_at`, 0 `-00-k4c38-` or denied-category leaks. Phase 2 (`full_text`) not yet started (`articles` rows = 0; `FORTUNEIDN` is queued 1st in Phase 2) and fleet status check pending completion (note: `KUMPARAN` `sitemap` `failed` `SSLError` matches pre-existing 07:00 WIB baseline). Holding on AC4 until Phase 2 `full_text` and the full scheduled crawl finish.

VERDICT: HELD (AC4)

## Dev log (newest first, 1-3 lines per session)
- 2026-12-16 AC3 wording, owner's call (only the owner changes an AC): `check_crawlers.py` `branches` counts total LISTED sections (`len(raw_branches)`), so it prints `branches=9, soft_branches=2` (9 - 2 = 7 crawled). Frozen AC3 text says `branches=7, soft_branches=2`, which cannot be printed while AC1 lists 9 keys and `soft_branches=2`.
- 2026-12-16 live branch AC3 dry-run: `FORTUNEIDN     OK       finance      9/2         13     3     3/3 (2178ch)    3.4` (`extractors: ["site", "site", "site"]`, `branches: 9, soft_branches: 2, out_of_scope: 0`, branch `finance` has zero `-00-k4c38-` URLs); `probe_branch_scope.py --website FORTUNEIDN --fail-on-url-keys` exit 0 (`fleet: 9 branches listed, 2 dropped as soft, 0 dropped as archive, 7 crawled, 0 keyed by URL`).
- 2026-12-16 dev handoff: red `ed4991d`, dev `b08ff17`. `ticket.py verify SRC-89`: `30 passed, 1 warning in 12.56s` (rc 0); `repo_rules.check_all('.')`: `[]`; unit batch (`test_website_name_validation`, `test_repo_hygiene`, `test_run_lock`, `test_primary_extractor`, `test_soft_branch_drop`, `test_kumparan_crawler`): `446 passed, 7 skipped, 3 warnings in 29.36s`. Site selector (`div#article-description` + `div#article-listicle`) extracts clean bodies with no repeated headline (`PRIMARY_EXTRACTOR = "site"`).

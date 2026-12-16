# SRC-83 (#650) -- SUARAMERDEKA: register suaramerdeka.com -- flat sitemap-news.xml, per-article category from the URL section
Status: HELD (AC4)
Held until: 2026-12-16 (AC4: completion of in-flight 2026-12-16 19:00 WIB scheduled crawl -- sitemap and full_text pending)
Round: 0 / 3
Red commit: c32140d
Contract frozen: 2026-12-16

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given saved copies of the index and of `sitemap-news.xml`, when `_get_branches` and `_scrape` run, then: the key set is exactly `{news}`, and no key is a URL; all 139 entries are parsed, each with a title and a `+07:00` timestamp; each entry's category is its URL section, so a `/bola/` entry has category `bola`, which `category_gate` denies, and `/nasional/` has `nasional`, which it allows; SUARAMERDEKA is in `WebsiteName`, `URL`, `CRAWLER_DICT`, `__main__.HEALTHY` and `OUTLET_NAMES`, and `validate_website_name("SUARAMERDEKA")` returns it. | test_src83_acceptance.py::test_ac1_* (3 tests) + test_website_name_validation.py | yes |
| AC2 | unit | Given 3 saved article pages (nasional, ekonomi, jawa-tengah), when the crawler extracts them, then: the body ends with the article's last paragraph, with no related-headline lines; `_get_reporter_from_text` returns the name without ", Suara Merdeka"; any date read from the page's `+0700` form parses to the same instant as the sitemap's `+07:00`. | test_src83_acceptance.py::test_ac2_* (6 cases) | yes |
| AC3 | live: `venv\Scripts\python.exe scripts/check_crawlers.py --website SUARAMERDEKA --sample-size 3` | Given prod after the merge, then the status is OK or FALLBACK, branches=1, soft_branches=0, links listed > 0 and all 3 samples have text. `scripts/experiments/probe_branch_scope.py --website SUARAMERDEKA --fail-on-url-keys` exits 0. | post-merge on dev `9b91d0e9` (2026-12-16 10:21 WIB): `SUARAMERDEKA   OK       news         1/0         179    3     3/3 (3324ch)    1.9` (`extractors=['site','site','site']`, `out_of_scope=0`, `cascaded=0`); probe exit 0 (`1 branches listed, 0 dropped as soft, 0 dropped as archive, 1 crawled, 0 keyed by URL`) | yes |
| AC4 | run: 1 | Given the first scheduled crawl after the merge, then SUARAMERDEKA's `crawl_log` row is `completed` with `article_count` > 0, and every other source's row keeps its previous status. | post-merge: first scheduled crawl | no (post-merge) |
| AC5 | owner | Given that robots.txt blocks GPTBot, OpenAI, CCBot, PerplexityBot and meta-externalagent by name but allows `*`, the owner decides whether to onboard suaramerdeka.com before `status: ready-for-dev` is applied. | Owner approved (issue #650 comment 2) | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src83_acceptance.py tests/unit/test_website_name_validation.py -q`

## Out of scope
- Whether `religi` should be kept for this source: its 3 titles are haji-operations news, the SRC-42 pattern, and it is denied today; `sitemap-web.xml`; `sitemap-image.xml`; Backfill; The SUARA (suara.com) source, which is a different outlet.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

QA Round 1 (2026-12-16, audited `9856ae6` / feat `8d873cd` / red `c32140d`; round not consumed per rule 12): 0 blockers, 0 follow-ups, 0 nits. `ticket.py verify SRC-83`: `23 passed, 1 warning in 21.88s`; `repo_rules.check_all('.')`: `[]`; unit batch (`test_website_name_validation.py`, `test_repo_hygiene.py`, `test_run_lock.py`): `53 passed, 1 warning in 30.62s`; no DB code/migration so `tests/integration` skipped. Acceptance tamper diff (`git diff c32140d..HEAD -- tests/unit/test_src83_acceptance.py`): empty. Mutation testing in isolated temp copy (`%TEMP%\src83-qa-mutants`, cleaned up): `6 / 6 killed` (`M1_url_key_branch`, `M2_include_all_sitemaps`, `M3_no_url_section_category`, `M4_missing_healthy_registration`, `M5_trafilatura_fallback`, `M6_keep_outlet_suffix`). AC1 PASS, AC2 PASS, AC5 PASS (owner approval in `#650` comment 2). Out of scope (`religi`, `sitemap-web.xml`, `sitemap-image.xml`, Backfill, `SUARA`): untouched. AC3 (post-merge live) and AC4 (`run: 1` post-merge scheduled crawl) held.

Post-merge live AC3 QA (2026-12-16 10:21 WIB, independent audit on `dev` `9b91d0e9583c24ae95f82437621b04a038cd4bb9`; round not consumed per rule 12): 0 blockers, 0 follow-ups, 0 nits. `repo_rules.check_all('.')`: `[]`; `ticket.py verify SRC-83`: `23 passed, 1 warning in 13.58s` (rc 0); tamper diff (`c32140d..HEAD -- tests/unit/test_src83_acceptance.py`): empty; `NEWS_L1/` and `NEWS_L2/` absent. Live `check_crawlers.py --website SUARAMERDEKA --sample-size 3`: `SUARAMERDEKA OK news 1/0 179 3 3/3 (3324ch) 1.9` (`extractors=['site', 'site', 'site']`, `out_of_scope=0`, `cascaded=0`, rc 0); `probe_branch_scope.py --website SUARAMERDEKA --fail-on-url-keys`: rc 0 (`1 branches listed, 0 dropped as soft, 0 dropped as archive, 1 crawled, 0 keyed by URL`). AC3 PASS. Holding solely for AC4 (`run: 1`, 2026-12-16 19:00 WIB scheduled crawl).

VERDICT: HELD (AC4)

Post-merge AC4 QA check (2026-12-16 21:21 WIB, independent audit on `dev` `6f9ecc64e218ae06a126ff55be3c4b4710798cc8`; round not consumed per rule 12): tonight's `2026-12-16 19:00 WIB` scheduled crawl (`logs/scheduled_crawl_2026-12-16_1908.log`, PID 6140 / worker 42820) is still in progress at `[sitemap 27/36] PIKIRANRAKYAT` (projected `full_text` 6,886s not yet started). `repo_rules.check_all('.')`: `[]`; combined Wave 2 pytest: `67 passed, 1 warning in 59.26s` (rc 0); tamper diff (`c32140d..HEAD -- tests/unit/test_src83_acceptance.py`): empty. `SUARAMERDEKA` has not yet been reached in Phase 1 (`sitemap`, queued at 31/36) or Phase 2 (`full_text`, queued 4th); 0 `crawl_log`, `sitemaps`, and `articles` rows so far. Fleet status check pending completion (note: `KUMPARAN` `sitemap` `failed` `SSLError` matches pre-existing 07:00 WIB baseline). Holding on AC4 until the scheduled crawl finishes.

VERDICT: HELD (AC4)

## Dev log (newest first, 1-3 lines per session)
- 2026-12-16 dev: red `c32140d`, feat `8d873cd`. Verify (`ticket.py verify SRC-83`): `23 passed, 1 warning in 14.36s`; `repo_rules.check_all('.')`: `[]`; unit batch (`test_website_name_validation.py`, `test_repo_hygiene.py`, `test_run_lock.py`): `53 passed, 1 warning in 22.95s`. Not pushed or merged.
- Live branch AC3 dry-run (2026-12-16 08:40 WIB): `check_crawlers.py --website SUARAMERDEKA --sample-size 3` -> `SUARAMERDEKA   OK       news         1/0         181    3     3/3 (4586ch)    2.1` (`Crawler health: OK=1, FALLBACK=0, PARTIAL=0, BROKEN=0, ERROR=0 (of 1)`); `probe_branch_scope.py --website SUARAMERDEKA --fail-on-url-keys` -> `SUARAMERDEKA OK 1 0 0 1 0 news` / `fleet: 1 branches listed, 0 dropped as soft, 0 dropped as archive, 1 crawled, 0 keyed by URL` (exit 0).
- AC1 fixture note: `tests/fixtures/suaramerdeka/sitemap-news.xml` (fetched 2026-12-16 08:36 WIB with `NewsAggregatorBot/1.0`) is trimmed to its newest 139 of 181 entries to match AC1's count; live `check_crawlers.py` parsed all 181 entries.

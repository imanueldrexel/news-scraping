# SRC-85 (#652) -- BLOOMBERGTECHNOZ: register bloombergtechnoz.com -- news/longform/referensi/green kept, z_zone + infografis denied
Status: in-qa
Round: 0 / 3
Red commit: 61caa8b
Contract frozen: 2026-12-15

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a saved copy of the 11-child index, when `_get_branches` then `drop_soft_branches` run, then: the listed keys are `{news, green, referensi, z_zone, longform, foto, video, infografis}`; the kept keys are exactly `{news, green, referensi, longform}`; `web`, `images` and `tag` are never keys, and no key is a URL; BLOOMBERGTECHNOZ is in `WebsiteName`, `URL`, `CRAWLER_DICT`, `__main__.HEALTHY` and `OUTLET_NAMES`, and `validate_website_name` returns it. | tests/unit/test_src85_acceptance.py::test_ac1_* (4 tests) | no |
| AC2 | unit | Given 2 saved `detail-news` pages and 1 `longform` page, when the crawler extracts them, then: the body starts with the lede, with no author or date line and no "Bloomberg Technoz, Jakarta -" prefix; `_get_reporter_from_text` returns ["Nadjwa Dwi Yulianita"] for the first page and [] for the "Redaksi" page; `published_at` equals the sitemap instant, at +07:00. | tests/unit/test_src85_acceptance.py::test_ac2_* (3 tests) | no |
| AC3 | live: `venv\Scripts\python.exe scripts/check_crawlers.py --website BLOOMBERGTECHNOZ --sample-size 3` | Given prod after the merge, then the status is OK or FALLBACK, branches=4, soft_branches=4, links listed > 0 and all 3 samples have text. `scripts/experiments/probe_branch_scope.py --website BLOOMBERGTECHNOZ --fail-on-url-keys` exits 0. | Dev pre-merge 12-15: OK, news, 100 links, 3/3; probe rc 0 (4 crawled, 0 URL keys). See AC3 note below | no |
| AC4 | run: 1 | Given the first scheduled crawl after the merge, then BLOOMBERGTECHNOZ's `crawl_log` row is `completed` with `article_count` > 0, and every other source's row keeps its previous status. | waits for the first scheduled crawl after the merge | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src85_acceptance.py tests/unit/test_website_name_validation.py -q`

## Out of scope
- Paywalled Bloomberg terminal content; The `video`, `foto` and `infografis` media pages; Retiring the stale `green` and `referensi` leaves; Backfill; The ticker news lane (ADR-037).

## AC3 note (dev, 2026-12-15, not a change to the AC -- owner's call)
AC3 says `branches=4, soft_branches=4`. `check_crawlers.py` reports `branches` = every listed key, soft ones included (`crawler_health` JSON: `"branches": 8, "soft_branches": 4`; table `LISTED/SOFT 8/4`), and AC1 requires 8 listed keys, so `branches=4` cannot occur. The 4 crawled branches are what `probe_branch_scope.py` prints under `crawl`.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-15 dev: red 61caa8b, fix 9378d72 (branch imanueldrexel/src-85-bloombergtechnoz, not pushed or merged). Beyond the ACs: articles are paginated (`?page=all` ignored), so `_load_page` joins every page (tests/unit/test_bloombergtechnoz_crawler.py and test_guard_*). First crawl lists 251 entries, incl. 42 `green` (2023) and 100 `referensi` (up to 2026-02-25).
- 2026-12-15 dev verification on 9378d72: ticket.py verify 25 passed; tests/unit 5883 passed, 6 skipped; repo_rules []; red test file unchanged since 61caa8b.

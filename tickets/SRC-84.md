# SRC-84 (#651) -- RRI: register rri.co.id -- 36 top-level section sitemaps (26 kept); 5,814 per-station copies and /en/ never listed
Status: ready-for-qa (qa-held)
Held until: 2026-12-17 (AC3, AC4: merge to dev, post-merge live check_crawlers/probe_branch_scope, and first scheduled crawl)
Round: 0 / 3
Red commit: 72d8490
Contract frozen: 2026-12-16

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a saved copy of the 5,886-child index, when `_get_branches` then `drop_soft_branches` run, then: 36 keys are listed and the 26 above are kept; the 10 named leaves are dropped as soft; 0 keys contain a station segment, `sitemap_web` or `/en/`, and no key is a URL; RRI is in `WebsiteName`, `URL`, `CRAWLER_DICT`, `__main__.HEALTHY` and `OUTLET_NAMES`, and `validate_website_name("RRI")` returns it. | tests/unit/test_src84_acceptance.py::test_ac1_* (5) | yes |
| AC2 | unit | Given saved article pages (nasional, internasional, ekonomi/bisnis), when the crawler extracts them, then: the body starts with the lede, with no date, "Pusat Pemberitaan" or "Poin Utama" lines; the body ends before "Kata Kunci"; `_get_reporter_from_text` returns ["Aditya Prabowo"], with no editor; `published_at` equals the sitemap instant, at +07:00. | tests/unit/test_src84_acceptance.py::test_ac2_* (10) | yes |
| AC3 | live: `venv\Scripts\python.exe scripts/check_crawlers.py --website RRI --sample-size 3` | Given prod after the merge, then the status is OK or FALLBACK, branches=36, soft_branches=10, links listed > 0 and all 3 samples have text. `scripts/experiments/probe_branch_scope.py --website RRI --fail-on-url-keys` exits 0 with no URL-KEYS. | owner merge, then live commands; branch dry-run and branches=36 vs 26 note in Dev log | no |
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

## Dev log (newest first, 1-3 lines per session)
- 2026-12-16 AC3 wording, owner's call (only the owner changes an AC): `scripts/check_crawlers.py` reports LISTED/SOFT (`len(raw_branches)`), printing `36/10` (`branches=36, soft_branches=10`; 36 - 10 = 26 crawled). Frozen AC3 says `branches=26, soft_branches=10`, which cannot be printed while AC1 lists 36 keys and drops 10 as soft.
- 2026-12-16 live branch AC3 dry-run at 20bd762: `RRI            OK       bisnis       36/10       50     3     3/3 (3023ch)    2.9` (`Crawler health: OK=1, FALLBACK=0, PARTIAL=0, BROKEN=0, ERROR=0 (of 1)`); `probe_branch_scope.py --website RRI --fail-on-url-keys` exit 0 (`fleet: 36 branches listed, 10 dropped as soft, 0 dropped as archive, 26 crawled, 0 keyed by URL`).
- 2026-12-16 dev handoff: red `72d8490`, dev `20bd762`. Site extractor (`#body-berita`, skipping `.noncontent`) yields clean lede-to-end bodies without chrome (`PRIMARY_EXTRACTOR = "site"`). `ticket.py verify SRC-84`: `29 passed, 1 warning in 19.05s` (rc 0); `repo_rules.check_all('.')`: `[]`; unit batch (`test_website_name_validation.py`, `test_repo_hygiene.py`, `test_run_lock.py`, `test_primary_extractor.py`): `94 passed, 1 warning in 23.42s`.

# SRC-75 (#573) -- INEWS: list every hard-news section, deduplicating by article id across www and regional hosts
Status: in-qa
Round: 0 / 3
Red commit: d6383d2
Contract frozen: 2026-12-04

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a fixture index with `finance/*`, `news/*`, `daerah`, soft sections (`sport`, `lifestyle`) and regional-subdomain entries, when `_get_branches` runs, then the key set is the finance + hard-news + `daerah` leaves, no soft key, and no key is a URL. | tests/unit/test_src75_acceptance.py::test_ac1_key_set_is_the_finance_hard_news_and_daerah_leaves | yes |
| AC2 | unit | Given two listed URLs with the same INEWS article id on different hosts, when the sitemap is scraped, then one `SitemapDTO` is produced (the live host's); a 404 is the only evidence that drops a host, a timeout never does. | tests/unit/test_src75_acceptance.py::test_ac2_one_dto_per_article_id_the_live_hosts_and_a_timeout_never_drops_a_host | yes |
| AC3 | live: `venv\Scripts\python.exe scripts/experiments/probe_branch_scope.py --website INEWS --fail-on-url-keys` | Given prod, when it runs, then exit 0, `soft=0`, branches > 1, and the issue carries one row per kept leaf (in/out + 3 sample titles). | live probe 2026-12-04: exit 0, n=36 soft=0 URL keys=0; leaf table on #573 | yes |
| AC4 | run: 1 | Given the next scheduled crawl, then INEWS's `crawl_log` row is `completed`, the run's new INEWS sitemaps contain 0 repeated article ids, and the issue records its listed URLs per day. | waits on the next scheduled crawl after the commit | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src75_acceptance.py -q`

## Out of scope
- Re-crawling SRC-29's dead backlog; the filter; extraction cost or provider; the other SRC-34 sources; the site extractor.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-04 dev r0: red d6383d2; every www leaf keyed by its path (branch_name_from_url; parents are rollups, skipped), regional subdomains never keyed, soft by name; get_news_in_bulk keeps one copy per /read/<id>/ (first live, 404/410 drop, timeout kept as fallback). SOURCE_SOFT_LEAVES[INEWS] += otomotif/motor, otomotif/aksesoris.
  test_inews_crawler's finance-only assertion superseded (not a red test). Stored 'finance' rows keep their name; new rows are 'finance/bisnis'. AC4 waits on the next scheduled crawl.
  qa_mutation_runner's inews_soft_leaves_empty re-anchored on the set's first lines (test_every_registered_mutant_matches_once).

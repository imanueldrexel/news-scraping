# SRC-75 (#573) -- INEWS: list every hard-news section, deduplicating by article id across www and regional hosts
Status: qa-passed (closed 2026-12-04)
Round: 1 / 3
Red commit: d6383d2
Contract frozen: 2026-12-04

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a fixture index with `finance/*`, `news/*`, `daerah`, soft sections (`sport`, `lifestyle`) and regional-subdomain entries, when `_get_branches` runs, then the key set is the finance + hard-news + `daerah` leaves, no soft key, and no key is a URL. | tests/unit/test_src75_acceptance.py::test_ac1_key_set_is_the_finance_hard_news_and_daerah_leaves | yes |
| AC2 | unit | Given two listed URLs with the same INEWS article id on different hosts, when the sitemap is scraped, then one `SitemapDTO` is produced (the live host's); a 404 is the only evidence that drops a host, a timeout never does. | tests/unit/test_src75_acceptance.py::test_ac2_one_dto_per_article_id_the_live_hosts_and_a_timeout_never_drops_a_host | yes |
| AC3 | live: `venv\Scripts\python.exe scripts/experiments/probe_branch_scope.py --website INEWS --fail-on-url-keys` | Given prod, when it runs, then exit 0, `soft=0`, branches > 1, and the issue carries one row per kept leaf (in/out + 3 sample titles). | live probe 2026-12-04: exit 0, n=36 soft=0 URL keys=0; leaf table on #573 | yes |
| AC4 | run: 1 | Given the next scheduled crawl, then INEWS's `crawl_log` row is `completed`, the run's new INEWS sitemaps contain 0 repeated article ids, and the issue records its listed URLs per day. | 2026-12-04 19:00 WIB crawl: crawl_log 9200 sitemap completed (5,977 new, all www), 9227 full_text completed (829 saved); 0 repeated ids (5,977 distinct slugs, 0 `/read/<id>/` copies, 0 already stored); listed/day 11-27..12-04: 82, 51, 30, 62, 59, 123, 146, 103 | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src75_acceptance.py -q`

## Out of scope
- Re-crawling SRC-29's dead backlog; the filter; extraction cost or provider; the other SRC-34 sources; the site extractor.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 0 (held) | NIT | Out of scope ("the filter") | `importance_filter.py` adds `otomotif/motor` and `otomotif/aksesoris` to `SOURCE_SOFT_LEAVES["INEWS"]` (CLAUDE.md SRC-50 mirror for `SOFT_BRANCH_DENY`; probe untouched), and `qa_mutation_runner.py` re-anchors `inews_soft_leaves_empty` for `test_every_registered_mutant_matches_once` | noted |
| N2 | 0 (held) | NIT | AC3 | The #573 leaf table collapses 4 `techno/*` leaves and 20 `regional/*` leaves into two summary rows (3 titles per group) instead of one row per kept leaf; QA ran `sample_branch_titles.py --website INEWS --all-kept` and verified 3 live titles for all 36 kept leaves (all hard news or mixed, 0 soft) | noted |
| N3 | 0 (held) | NIT | none | `inews_crawler.py:97` logs `len(copies)` (all `/read/<id>/` ids, including single-host ones) rather than only multi-host ids; `test_inews_crawler.py` (SRC-27 legacy test, not acceptance file) was updated for the widened scope | noted |
| N4 | 1 | NIT | -- | 5,340 of the run's 5,977 new rows predate 11-27, back to 2023-03, because each widened leaf lists up to 200 items. 4,977 are `pending` and drain through the normal newest-first queue (about $0.35 extraction). This is the sections' history, not a repeat; extraction cost is out of scope. | noted |

## QA log
- 2026-12-04 QA round 1 on `c99f9db` -- **PASS**. Verify passes (SRC-75 2, SRC-76 1, SRC-77 3). `tests/unit`: 5070 passed, 6 skipped (244 s); no DB code or migration, so no `tests/integration`. Tampering against the red commit: empty. No crawler or filter change since the HELD pass on 4f3d678. AC1-AC3 were verified there and are not re-opened (rule 7). AC4 (`run: 1`): the 19:00 WIB crawl ran. `crawl_log` 9200 (sitemap) is `completed` with 5,977 new rows, and 9227 (full_text) is `completed` with 829 saved. `scripts/experiments/qa_2026-12-04/src75_slug_repeats.py`: every new row is `www.inews.id/<section>/<slug>`, 5,977 distinct slugs, 0 repeated in the run, 0 matching an older INEWS row, and no regional `/read/<id>/` copy stored. Listed URLs per posted_at day 11-27..12-04: 82 / 51 / 30 / 62 / 59 / 123 / 146 / 103 (recorded on #573). PASS.
- 2026-12-04 QA pass on `4f3d678` (HELD AC4, round not consumed, rule 12): Verify (`ticket.py verify SRC-75`) 2 passed; `tests/unit` 5066 passed, 6 skipped (no DB code/migration, no integration run); tamper `git diff d6383d2..HEAD -- tests/unit/test_src75_acceptance.py` empty. AC1/AC2 verified + 7/7 mutants killed in a clean `git archive HEAD` scratch copy (`finance_only`, `keep_parents`, `no_soft_skip`, `url_key_fallback`, `no_dedup`, `timeout_drops_host`, `first_copy_even_404`; control 2 passed). AC3 live `probe_branch_scope.py --website INEWS --fail-on-url-keys` exit 0 (`INEWS OK n=36 soft=0 arch=0 crawl=36`, 0 URL keys); all 36 keys have `is_soft_branch=False` and `category_gate != "deny"`; `sample_branch_titles.py --website INEWS --all-kept` returned 3 live titles for all 36 kept leaves. Out of scope clean. AC4 (`run: 1`) waits on `NewsAggregator Scheduled Crawl (evening)` at 2026-12-04 19:00 WIB (morning 07:00 crawl ran before `bb7dc64` at 08:28 WIB).

## Dev log (newest first, 1-3 lines per session)
- 2026-12-04 dev r0: red d6383d2; every www leaf keyed by its path (branch_name_from_url; parents are rollups, skipped), regional subdomains never keyed, soft by name; get_news_in_bulk keeps one copy per /read/<id>/ (first live, 404/410 drop, timeout kept as fallback). SOURCE_SOFT_LEAVES[INEWS] += otomotif/motor, otomotif/aksesoris.
  test_inews_crawler's finance-only assertion superseded (not a red test). Stored 'finance' rows keep their name; new rows are 'finance/bisnis'. AC4 waits on the next scheduled crawl.
  qa_mutation_runner's inews_soft_leaves_empty re-anchored on the set's first lines (test_every_registered_mutant_matches_once).

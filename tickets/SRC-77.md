# SRC-77 (#575) -- LIPUTAN6: list every hard-news leaf (news, regional, global, saham, ...), not only bisnis
Status: qa-passed (closed 2026-12-04)
Round: 1 / 3
Red commit: 35672e0
Contract frozen: 2026-12-04

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a fixture index with `<section>/sitemap-news.xml` leaves for finance (`bisnis`, `saham`), hard news (`news`, `regional`, `global`), soft (`bola`, `lifestyle`, `showbiz`, `photo`, `video`, `opini`) and `<section>/sitemap-archive.xml` entries, when `_get_branches` runs, then the key set is exactly the finance + hard-news leaves, no soft or archive key, and no key is a URL. | tests/unit/test_src77_acceptance.py::test_ac1_key_set_is_exactly_the_finance_and_hard_news_leaves | yes |
| AC2 | unit | Given the widened key set, then `is_soft_branch` is False for every key, and any `SOFT_BRANCH_EXCEPTIONS` entry is one the category gate does not also deny (SRC-52). | tests/unit/test_src77_acceptance.py::test_ac2_no_widened_key_is_soft_and_exceptions_are_not_category_denied | yes |
| AC3 | live: `venv\Scripts\python.exe scripts/experiments/probe_branch_scope.py --website LIPUTAN6 --fail-on-url-keys` | Given prod, when it runs, then exit 0, `soft=0`, branches > 1, and the issue carries one row per live leaf (in/out + 3 sample titles from `sample_branch_titles.py --website LIPUTAN6 --all-kept`), with `feeds`, `tag`, `islami`, `hot`, `on-off` decided. | live probe 2026-12-04: exit 0, n=8 soft=0 URL keys=0; leaf table on #575 | yes |
| AC4 | run: 1 | Given the next scheduled crawl, then LIPUTAN6's `crawl_log` row is `completed` with no `SitemapIndexUnavailable`, and the issue records its listed URLs per day. | 2026-12-04 19:00 WIB crawl: crawl_log 9206 sitemap completed (350 new), error_msg empty (no SitemapIndexUnavailable), 9233 full_text completed (270); listed/day 11-30..12-04: 72, 96, 105, 257, 169 | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src77_acceptance.py -q`

## Out of scope
- The `bisnis` pattern repair itself (SRC-69); the filter; extraction cost or provider; the other SRC-34 sources; backfill; the site extractor.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 0 (held) | NIT | Out of scope ("the filter") | `importance_filter.py` adds `SOURCE_SOFT_LEAVES["LIPUTAN6"]={"islami", "citizen6"}` (CLAUDE.md SRC-50 mirror for `SOFT_BRANCH_DENY`; probe untouched; 0 gold rows affected) | noted |
| N2 | 0 (held) | NIT | Rule 10 (superseded test) | `tests/unit/test_src69_acceptance.py` (SRC-69 already `qa-passed`; explicitly left widening to SRC-34/39) widened `test_ac1` expected set `bisnis` -> `bisnis+news` while keeping archive/no-URL-key checks intact, logged in both `SRC-69.md` and `SRC-77.md`; legacy `test_liputan6_crawler.py` updated similarly | noted |

## QA log
- 2026-12-04 QA round 1 on `c99f9db` -- **PASS**. Verify passes (SRC-75 2, SRC-76 1, SRC-77 3). `tests/unit`: 5070 passed, 6 skipped (244 s); no DB code or migration, so no `tests/integration`. Tampering against the red commit: empty. No crawler or filter change since the HELD pass on 4f3d678. AC1-AC3 were verified there and are not re-opened (rule 7). AC4 (`run: 1`): the 19:00 WIB crawl ran. `crawl_log` 9206 (sitemap) is `completed` with 350 new rows and an empty `error_msg`, so there is no `SitemapIndexUnavailable`; 9233 (full_text) is `completed` with 270. Listed URLs per posted_at day 11-30..12-04: 72 / 96 / 105 / 257 / 169, which jumps from ~100 to 257 on 12-03, the first full day after widening (recorded on #575). PASS.
- 2026-12-04 QA pass on `4f3d678` (HELD AC4, round not consumed, rule 12): Verify (`ticket.py verify SRC-77`) 3 passed; `tests/unit` 5066 passed, 6 skipped (no DB code/migration, no integration run); tamper `git diff 35672e0..HEAD -- tests/unit/test_src77_acceptance.py` empty. AC1/AC2 verified + 6/6 mutants killed in a clean `git archive HEAD` scratch copy (`bisnis_only`, `no_soft_skip`, `allow_archive`, `no_hyphen_key`, `url_keyed_branch`, `liputan6_source_soft_empty`; control 3 passed). AC3 live `probe_branch_scope.py --website LIPUTAN6 --fail-on-url-keys` exit 0 (`LIPUTAN6 OK n=8 soft=0 arch=0 crawl=8`, 0 URL keys); all 8 kept keys have `is_soft_branch=False` and `category_gate != "deny"`; `sample_branch_titles.py --website LIPUTAN6 --all-kept` confirmed 3 live titles for all 8 kept leaves; live index has 35 `<loc>` (14 `-news.xml`, 5 archive-only, 2 `quran`), all accounted for on #575 with `feeds`, `tag`, `islami`, `hot`, `on-off` decided. Out of scope clean. AC4 (`run: 1`) waits on `NewsAggregator Scheduled Crawl (evening)` at 2026-12-04 19:00 WIB (morning 07:00 crawl ran before `00afb22` at 08:09 WIB).

## Dev log (newest first, 1-3 lines per session)
- 2026-12-04 dev r0: red 35672e0; every live `<section>/sitemap-news.xml` keyed by section (`[a-z0-9-]+`, so cek-fakta), soft skipped by name; SOURCE_SOFT_LEAVES[LIPUTAN6]=islami/citizen6 (sampled). saham/feeds/tag gone from the index, hot/on-off archive-only.
  Superseded assertions updated (not this ticket's red tests): SRC-69 test_ac1 (bisnis-only -> bisnis+news, SRC-69 scoped itself to 'the one section kept today') and test_liputan6_crawler. AC4 waits on the next scheduled crawl.

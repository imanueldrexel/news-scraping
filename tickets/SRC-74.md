# SRC-74 (#572) -- SUARA: list every hard-news section's sitemap-news.xml, not only bisnis
Status: qa-passed
Round: 1 / 3
Red commit: f2bd767
Contract frozen: 2026-12-03

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a fixture index with `<section>/sitemap-news.xml`, `sitemap-web.xml` and `sitemap-image.xml` entries for hard-news, soft and undecided sections, when `_get_branches` runs, then the key set is exactly the hard-news sections' news leaves (never `-web`/`-image`), and no key is a URL. | tests/unit/test_src74_acceptance.py::test_ac1_key_set_is_exactly_the_hard_news_news_leaves | yes |
| AC2 | unit | Given the widened key set, then no key is a soft vertical by `is_soft_branch` or `SOURCE_SOFT_LEAVES['SUARA']`, and any `SOFT_BRANCH_EXCEPTIONS` entry is one the category gate does not also deny (SRC-52). | tests/unit/test_src74_acceptance.py::test_ac2_no_widened_key_is_soft_and_exceptions_are_not_category_denied | yes |
| AC3 | live: `venv\Scripts\python.exe scripts/experiments/probe_branch_scope.py --website SUARA --fail-on-url-keys` | Given prod, when it runs, then exit 0, `soft=0`, branches > 1, and the issue carries one row per live section (in/out + 3 sample titles from `sample_branch_titles.py --website SUARA --all-kept`), with `otomotif` and `bri` decided. | probe exit 0, 7 branches, soft=0, 0 URL keys (2026-12-03); section table on #572 | yes |
| AC4 | run: 1 | Given the next scheduled crawl, then SUARA's `crawl_log` row is `completed` with no `SitemapIndexUnavailable`, and the issue records its listed URLs per day. | 2026-12-03 19:00 WIB crawl: crawl_log 9067 sitemap completed (1254), 9092 full_text completed (511), no SitemapIndexUnavailable (log: only KUMPARAN); listed URLs/day 12-01 110, 12-02 204, 12-03 162 (to 19:00) vs 28-77 before | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src74_acceptance.py -q`

## Out of scope
- The filter, extraction cost or provider (the GLM move is separate), the other SRC-34 sources, backfill, the site extractor.
- Suara regional sub-brands outside `www.suara.com`.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 (held) | NIT | Out of scope ("the filter") | `importance_filter.py` gains `SOURCE_SOFT_LEAVES["SUARA"]={bri}`: the CLAUDE.md-mandated SRC-50 home of `SOFT_BRANCH_DENY`, named by AC2 itself; the probe is untouched | noted |
| N2 | 1 (held) | NIT | none | `tests/unit/test_suara_crawler.py` (SRC-12's test, not the acceptance file) was rewritten to the widened set: its `"news" not in branches` assertion is exactly the old requirement this ticket supersedes | noted |

## QA log
- 2026-12-03 QA round 1 on 736cc08 (PASS): Verify 2 passed; tests/unit 5039 passed, 6 skipped, 4 failed -- all red acceptance tests of other tickets (SRC-78 5d27493, SYS-261 bf1c5df at 21:10), not a regression (no DB code/migration, no integration run); tamper diff vs red commit empty; no scraper/filter change since the held pass, so its 5/5 mutants stand. AC3 probe re-run exit 0 `SUARA OK n=7 soft=0`, 0 URL keys. AC4: 19:00 crawl processed all 7 keys incl. news/wawancara/kotaksuara (1000 attempted); crawl_log 9067/9092 completed, no SitemapIndexUnavailable for SUARA; listed URLs per day posted on #572.
- 2026-12-03 QA pass on b0e5f91 (HELD, round not consumed, rule 12): Verify 2 passed; tests/unit 5039 passed, 6 skipped, 2 failed -- both `test_src78_acceptance.py` (SRC-78's red commit 5d27493, fix parked on branch src-78), not a regression of this diff (no DB code/migration, no integration run); tamper `git diff f2bd767..HEAD -- tests/unit/test_src74_acceptance.py` empty; AC3 probe exit 0 `SUARA OK n=7 soft=0 arch=0 crawl=7`, 0 keyed by URL; live index 48 `<loc>` = 16 sections, each a row of the #572 table, `otomotif` (in) and `bri` (out) decided. Mutants (scratch tree, acceptance tests): bisnis-only, no soft skip, bri not denied, `-web`/`-image` matched, URL-keyed fallback -- 5/5 red, control green. AC1-AC3 verified; the next pass re-checks only AC4 (first scheduled crawl after 16:00, i.e. 2026-12-03 19:00) plus the suites.

## Dev log (newest first, 1-3 lines per session)
- 2026-12-03 r0: `_get_branches` matches every `www.suara.com/<section>/sitemap-news.xml`, skips soft names; `SOURCE_SOFT_LEAVES["SUARA"]={bri}` (sponsored), `otomotif` kept (industry). AC4 waits on the next scheduled crawl.

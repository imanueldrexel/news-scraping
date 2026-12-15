# SRC-82 (#649) -- INILAH: register inilah.com -- one flat sitemap-news.xml branch, per-category sitemaps skipped
Status: qa-held
Held until: 2026-12-15 (AC3, AC4: the owner-approved merge of this branch into dev, then the live check and the first scheduled crawl)
Round: 0 / 3
Red commit: ac0dd94
Contract frozen: 2026-12-14

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a saved copy of `/sitemap.xml` (30 children) and of `sitemap-news.xml`, when `_get_branches` runs, then: the key set is exactly `{news}`, pointing at `sitemap-news.xml`; no `categories/*` or `tracker` link is a branch, and no key is a URL; parsing the saved news sitemap yields 228 entries, each with a title and a timestamp; INILAH is in `WebsiteName`, `URL`, `CRAWLER_DICT`, `__main__.HEALTHY` and `OUTLET_NAMES`, and `validate_website_name("INILAH")` returns it. | test_src82_acceptance.py::test_ac1_* (3 tests) + test_website_name_validation.py | yes |
| AC2 | unit | Given 3 saved article pages, when the crawler extracts them, then: the body starts with the lede, with no repeated headline and no photo-credit line; `_get_reporter_from_text` returns the JSON-LD author name; `published_at` from the sitemap is 10:01 +07:00 for the fixture whose JSON-LD says 03:01Z. | test_src82_acceptance.py::test_ac2_* (5 cases) | yes |
| AC3 | live: `venv\Scripts\python.exe scripts/check_crawlers.py --website INILAH --sample-size 3` | Given prod after the merge, then the status is OK or FALLBACK, branches=1, soft_branches=0, links listed > 0 and all 3 samples have text. `scripts/experiments/probe_branch_scope.py --website INILAH --fail-on-url-keys` exits 0. | post-merge; dev pre-check from the branch 2026-12-15 01:03 WIB: OK, branches=1/0 soft, links 301, 3/3 text; probe exit 0 | no |
| AC4 | run: 1 | Given the first scheduled crawl after the merge, then INILAH's `crawl_log` row is `completed` with `article_count` > 0, and every other source's row keeps its previous status. | post-merge: first scheduled crawl | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src82_acceptance.py tests/unit/test_website_name_validation.py -q`

## Out of scope
- Reading the per-category sitemaps or deriving a category from the article page; A per-source soft-content gate beyond the SYS-37 probe; Backfill; The RSS feed (robots disallows `/rss/`).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | - | Mutant `body.find_all(_BODY_TAGS)` (recursive) survives: the 3 saved pages hold no extra p/h/list element below the body's direct children, so nothing guards the direct-children choice. | noted |
| N2 | 1 | NIT | - | `scripts/backfill_missing_articles.py` outlet list has no INILAH (Backfill is out of scope). | noted |
| N3 | 1 | NIT | - | `probe_branch_scope.py --fail-on-url-keys` exits 0 on `NO_INDEX` (seen 01:23:19 WIB during a 502): at AC3 time read it with `check_crawlers`, not alone. | noted |

Round 1 (2026-12-15, audited 8f03208), no blocker, no follow-up. Verify 22 passed; tests/unit 5874 passed, 6 skipped; repo_rules `[]`; no DB code or migration, so tests/integration not run. Tamper diff `ac0dd94..HEAD` on the acceptance test: empty. Mutants on a git-archive copy: 19/20 killed (the survivor is N1, equivalent on the fixtures). Out of scope: no category sitemap read, no derived category, no per-source soft gate, no backfill, no RSS. HELD on AC3 and AC4 (not merged, not pushed), so the round is not consumed. Pre-check from the branch, not evidence for AC3: 01:23:19 WIB HTTP 502 on `/sitemap.xml` (BROKEN); 01:23:55 WIB OK, branches=1/0, links 302, DTOs 3, 3/3 text, probe exit 0.

## Dev log (newest first, 1-3 lines per session)

- 2026-12-15 dev: red ac0dd94, feat d005f17. Verify 22 passed; tests/unit 5874 passed, 6 skipped; repo_rules [] ; no DB code or migration. Not pushed or merged.
- AC1 fixture note: `sitemap-news.xml` is trimmed to its newest 228 of 301 entries (fetched 00:49 WIB). The probe's 10:30 WIB window had rolled off; all 301 also parsed live (check_crawlers: 301 links).
- Fetch note: inilah.com answered 522 / failed DNS from about 23:45 to 00:46 WIB on 12-14/15, then 200.

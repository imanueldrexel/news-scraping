# SRC-86 (#653) -- INFOBANKNEWS: register infobanknews.com -- news-sitemap.xml only (Yoast index ignored), Poin Penting box stripped
Status: qa-passed
Round: 1 / 3 (2026-12-15 final AC4 check: PASS)
Red commit: 435ea01
Contract frozen: 2026-12-14

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given saved copies of `news-sitemap.xml` and the Yoast `sitemap.xml`, when `_get_branches` and `_scrape` run, then: the key set is exactly `{news}`, pointing at `news-sitemap.xml`; none of the 128 Yoast children is a key, and no key is a URL; all 32 entries are parsed, each with a title and a `+07:00` timestamp; INFOBANKNEWS is in `WebsiteName`, `URL`, `CRAWLER_DICT`, `__main__.HEALTHY` and `OUTLET_NAMES`, and `validate_website_name` returns it. | test_src86_acceptance.py::TestAC1Registration, TestAC1Listing (10 tests, green) | yes (QA r1) |
| AC2 | unit | Given 3 saved article pages, when the crawler extracts them, then: the body starts with the lede ("Jakarta – …"), with no "Poin Penting" heading or bullets; the body has no "(*)" or "Editor: …" tail; `_get_reporter_from_text` returns the JSON-LD author names; `published_at` equals the sitemap instant, at +07:00. | test_src86_acceptance.py::TestAC2Extraction (6 tests x 3 pages, green) | yes (QA r1) |
| AC3 | live: `venv\Scripts\python.exe scripts/check_crawlers.py --website INFOBANKNEWS --sample-size 3` | Given prod after the merge, then the status is OK or FALLBACK, branches=1, soft_branches=0, links listed > 0 and all 3 samples have text. `scripts/experiments/probe_branch_scope.py --website INFOBANKNEWS --fail-on-url-keys` exits 0. | pre-merge: 2/2 OK on a quiet IP at 543eace (before 6cec5e4); earlier busy-IP runs hit HTTP 429. QA re-runs it once | yes (QA r1, pre-merge at 6cec5e4) |
| AC4 | run: 1 | Given the first scheduled crawl after the merge, then INFOBANKNEWS's `crawl_log` row is `completed` with `article_count` > 0, and every other source's row keeps its previous status. | waits for the first scheduled crawl after merge | yes (QA 2026-12-15, 19:00 WIB crawl) |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src86_acceptance.py tests/unit/test_website_name_validation.py -q`

## Out of scope
- The Yoast post archive (backfill); Infobank's events and magazine pages; Using the "Poin Penting" summary as a newsletter summary; The SYS-37 probe threshold.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | - | A "Poin Penting" box wrapped in a `<div>` stays in the body (synthetic input; not on the saved or sampled pages). | noted |
| N2 | 1 | NIT | - | Text inside a `<table>` in the body is not read, since only `p`/`li`/`h2`/`h3` are (synthetic input; not on the saved or sampled pages). | noted |
| N3 | 1 | NIT | - | `news-sitemap.xml` is fetched twice per listing (`list_branches`, then `_scrape`); seen in the live run. | noted |

## QA round 1 -- HELD (AC4), 2026-12-14, audited 6cec5e4 (HEAD 6a7c178)

No blocker, no follow-up. Round not consumed (rule 12). Offline with `QDRANT_URL=http://127.0.0.1:1`; no Postgres or `:8000` access.

- Rule 10: acceptance diff since 435ea01 is empty; `tests/` changes are only the 5 fixtures and the two `test_src86_*` files. `constants.py`, `crawler.py`, `backfill_missing_articles.py`, `OPERATIONS.md` unchanged.
- Verify 42 passed; `test_run_lock.py` alone 29 passed; guard batch (8 files, run_lock first) 518 passed, 6 skipped; `repo_rules.check_all('.') == []`; full `tests/unit` 5958 passed, 6 skipped, 671 s.
- AC1 PASS: 32/32 entries with title and +07:00, branches `{news}`, all registrations, `validate_website_name` returns it. AC2 PASS: the 3 saved pages start at the lede, carry their JSON-LD author, no box or tail.
- Mutants in `%TEMP%` copies (removed): 44/44 killed by acceptance + regressions, 17 of them by the frozen acceptance file alone (every AC1 one and the headline AC2 ones).
- AC3 PASS, one run at 12:42 WIB, pre-merge from this branch (no `.env`, no env overrides, no `--log-db`): exit 0, `INFOBANKNEWS OK news 1/0 33 DTOs 3 detail 3/3 (3114ch)`, report `branches=1 soft_branches=0 sitemap_links=33`, extractors site x3. A read-only recorder wrapped the same script to keep statuses and bodies: 5/5 requests HTTP 200, no `Retry-After` or challenge; bodies (2946/3017/3381 chars) start "Jakarta", no "Poin Penting", "(*)" or "Editor:". `probe_branch_scope.py --fail-on-url-keys` exit 0, 1 branch `news`, 0 URL-keyed. The health report was deleted.
- AC4 HELD: first scheduled crawl after the merge. Also check its log and `crawl_log` for HTTP 429: the host is not paced and no 429 here does not rule one out on about 33 article fetches.

VERDICT: HELD (AC4)

## QA final AC4 -- PASS, 2026-12-15, audited 8dd52b8 (dev, nothing pushed)

Run source: `logs/scheduled_crawl_2026-12-15_1900.log` (19:00-20:21 WIB, `SUMMARY: 32 sources`, 31 crawled, TEMPO skipped by SRC-56) and read-only `crawl_log` (UTC rows started 12:0x-13:2x). No source or test edited; no database write; `:8000` untouched.
- AC4: `INFOBANKNEWS` `crawl_log` sitemap 13 / full_text 6; both rows `completed`, `article_count` 6 > 0. Log: 19:03:39 sitemap ok; 19:13:36 full_text ok (8 s). 7 of 13 article fetches got HTTP 429 (all `?page=all`, 19:13:41-44), logged `7 not counted (first transient failure, cooldown-stamped)`; 6 saved. The status is `completed` and `article_count` 6 > 0, so AC4 holds. The 429 burst is the one the dev log predicted (no `HOST_MIN_INTERVAL_S` for this host, ~13 unpaced fetches); the 7 skipped articles are retried by the next crawl. NIT, not filed: if the 429 share stays near 50% on later runs, a pacing entry is the owner's call.
- Every other source keeps its previous status: all 30 other crawled sources have the same status as in their previous run (29 `completed` on both rows) (2026-12-15 00:xx UTC / 07:03 WIB). KUMPARAN `sitemap` `failed` (`sitemap index did not load: SSLError after 3 retries`) is pre-existing: it failed at 00:07 UTC too. TEMPO skipped (SRC-56), pre-existing.
- Checks at 8dd52b8: `ticket.py verify SRC-86` all green (counts in the report), `repo_rules.check_all('.') == []`. AC1-AC3 pass (ledger above); no open blocker.

VERDICT: PASS

## Dev log (newest first, 1-3 lines per session)

## SRC-86 Interrogate F1-F4 fixed offline, handed to QA (2026-12-14)

Fix commit 6cec5e4. No request to infobanknews.com, no Postgres, Qdrant or `:8000` access in this pass.

- F1: the "Poin Penting" box is matched through `&nbsp;`, a trailing colon, split `<strong>`, `p`/`h2`/`h3`/`h4`, with `ul`/`ol` after blank spacers, and only where it opens the body; a later section of that name stays.
- F2: `<br>` stays a line boundary (a newline in the page source does not), the tail is cut line by line until nothing changes, and `_END_MARK`/`_EDITOR` are anchored so "(*)" footnotes and "Editor:" prose stay.
- F3: `@graph`, top-level list, list `@type` and HTML comments are read; non-article graph nodes (`Comment`) are not; `Organization` stays rejected. **Not as briefed:** `script.get_text()` returns `''` for a `<script>` on the pinned bs4 4.9.3, which would have dropped every author, so `"".join(script.contents)` is read instead.
- F4: 34 new regression cases; 23 of them fail on a `git archive` export of 55f105f, the rest are guards. 13 of 13 mutants of the fixed crawler turn the file red.
- Bodies and reporter names of the 3 saved fixtures are identical before and after.
- Known limit of the anchored tail, not seen on the real pages: these are now kept, and were cut before: "(*) Name Editor: X" on one line with no `<br>`; "(*) Name" after unpunctuated prose; an inline lowercase name after "Editor:". A bare trailing "(*)" is still cut.
- Pacing: no `HOST_MIN_INTERVAL_S` entry, per `constants.py:31-33` ("pace only where measured"). Watch `crawl_log` and the log for HTTP 429 at AC4; the first crawl fetches about 32 articles unpaced.
- AC3: the 2/2 live pass below ran at 543eace, before this fix. QA should run it once on a quiet IP.

Offline at 6cec5e4 (`QDRANT_URL=http://127.0.0.1:1`): Verify 42 passed; `test_run_lock.py` alone 29 passed; batch with run_lock first (acceptance, regressions, website names, repo hygiene, newsletter copy) 172 passed; `repo_rules.check_all('.') == []`; full `tests/unit` 5958 passed, 6 skipped, 578 s (the `test_sys278` CRLF case did not occur); the frozen acceptance test and the out-of-scope files are unchanged.

## SRC-86 429 diagnosis and quiet-IP AC3 re-check -- 2/2 green on the unchanged build (2026-12-14)

Supersedes the AC3 "Check" cell, the "Open item" line and the "Untested: ... request headers" line below. No code changed.

### 429 diagnosis (11:23-11:24 WIB, 10 GETs, 2.5 s apart)
10/10 answered HTTP 200, including 5/5 article fetches with the loader's exact headers (one of them a URL that had 429'd three times) and 4/4 with only the User-Agent; no 403, no challenge page. The request headers do not by themselves cause the 429. The 429 did not reproduce, so its cause is unknown and it can recur.

### AC3, unmodified default command (no env overrides, no `.env`, 11:37-11:38 WIB, on 543eace)
Run A, 11:37:30, exit 0, wall 13.2 s:
```
2026-12-14 11:37:41,443 INFO Scrape news on INFOBANKNEWS
SOURCE         STATUS   BRANCH       LISTED/SOFT LINKS  DTOs  DETAIL(ok/tot)  SECS   NOTE
------------------------------------------------------------------------------------------------------------------------------------
INFOBANKNEWS   OK       news         1/0         32     3     3/3 (2610ch)    1.5    

Crawler health: OK=1, FALLBACK=0, PARTIAL=0, BROKEN=0, ERROR=0 (of 1)
```
Run B, 11:38:02 (15 s pause), exit 0, wall 13.0 s:
```
2026-12-14 11:38:13,582 INFO Scrape news on INFOBANKNEWS
SOURCE         STATUS   BRANCH       LISTED/SOFT LINKS  DTOs  DETAIL(ok/tot)  SECS   NOTE
------------------------------------------------------------------------------------------------------------------------------------
INFOBANKNEWS   OK       news         1/0         32     3     3/3 (3114ch)    1.5    

Crawler health: OK=1, FALLBACK=0, PARTIAL=0, BROKEN=0, ERROR=0 (of 1)
```
`probe_branch_scope.py --website INFOBANKNEWS --fail-on-url-keys`, exit 0:
```
source           status        n soft arch crawl fin  keys
INFOBANKNEWS     OK            1    0    0     1   0  news

fleet: 1 branches listed, 0 dropped as soft, 0 dropped as archive, 1 crawled, 0 keyed by URL
```

## SRC-86 dev round 0 -- built and committed locally, nothing pushed, #653 untouched (2026-12-14)

Status stays `in-dev`: a cross-vendor Interrogate comes next. **Open item before QA: AC3 is not met reliably (HTTP 429, below).**

### Commits (base 52fc51d)
- 435ea01 `test(SRC-86): red acceptance tests and fixtures` -- `test_src86_acceptance.py` unchanged since.
- deaba87 `feat(SRC-86): register INFOBANKNEWS crawler` -- crawler, the five registrations, `test_src86_regressions.py`.
- the ledger commit that adds this section (see `git log`).

### Tests (`QDRANT_URL=http://127.0.0.1:1`)
- Red on 52fc51d, the Verify command: 6 failed, 22 errors (`KeyError`: source not registered), 14 passed (existing `test_website_name_validation.py`).
- Verify on deaba87: 42 passed. Acceptance + regressions: 58 passed.
- `test_run_lock.py` alone: 29 passed. Guard batch (run_lock first): 773 passed, 6 skipped. `repo_rules.check_all('.') == []`.
- Full `tests/unit`: 5924 passed, 6 skipped, 877 s.

### Fixtures (captured 2026-12-14 ~10:55 WIB, `NewsAggregatorBot/1.0`, 1.6 s apart)
- `news-sitemap.xml` 32 entries; `/sitemap.xml` redirects to `sitemap_index.xml`, 128 children.
- 3 of 8 articles read. Seen on the real pages and not in the issue: a contributor name after the marker (`(*) Alfi Salima Puteri`), cut with it; `<title>` is "Loading..." (headline comes from `news:title`).
- The committed extractor run offline on all 8 saved pages: each starts at the "Jakarta – " lede, none keeps "Poin Penting", "(*)", "Editor:" or "Baca juga", each has its JSON-LD author.

### AC3, live, pre-merge (read-only; no `.env`, no `--log-db`)
Politeness was set by env (`HOST_MAX_CONCURRENCY=infobanknews.com=1`, `HOST_MIN_INTERVAL_S` as noted). Production has no spacing for this host and fetches in parallel threads.

Run 1, 11:01 WIB, 1.6 s spacing, exit 1:
```
INFOBANKNEWS   PARTIAL  news         1/0         33     3     0/3 (0ch)       6.9    listing OK but article body extraction returned empty
Crawler health: OK=0, FALLBACK=0, PARTIAL=1, BROKEN=0, ERROR=0 (of 1) | needs attention: INFOBANKNEWS
```
(all three: `Status Code: 429`)

Run 2, 11:05 WIB, 1.6 s spacing, exit 0:
```
INFOBANKNEWS   OK       news         1/0         33     3     2/3 (3199ch)    6.9
Crawler health: OK=1, FALLBACK=0, PARTIAL=0, BROKEN=0, ERROR=0 (of 1)
```
(one `Status Code: 429`)

Run 3, 11:08 WIB, 5 s spacing, exit 0:
```
SOURCE         STATUS   BRANCH       LISTED/SOFT LINKS  DTOs  DETAIL(ok/tot)  SECS   NOTE
INFOBANKNEWS   OK       news         1/0         33     3     3/3 (2610ch)    20.5
Crawler health: OK=1, FALLBACK=0, PARTIAL=0, BROKEN=0, ERROR=0 (of 1)
```

Branch probe, `probe_branch_scope.py --website INFOBANKNEWS --fail-on-url-keys`, exit 0:
```
source           status        n soft arch crawl fin  keys
INFOBANKNEWS     OK            1    0    0     1   0  news
fleet: 1 branches listed, 0 dropped as soft, 0 dropped as archive, 1 crawled, 0 keyed by URL
```

Two more passes of the same script at 5 s spacing (11:10 and 11:15, wrapped to print bodies): each got 429 on 2 of 3 articles. The two bodies served (harga emas Pegadaian, DPR Minta Wapres Amran) used the site extractor and start at the lede with no "Poin Penting", "(*)" or "Editor:". So 2 distinct live bodies were read, not 3.

### The 429 (open)
- Crawler article fetches: 8 of 15 answered 429 (runs above). Sitemap fetches: never. No `Retry-After`; Cloudflare in front of Next.js.
- Plain `requests` with only the User-Agent: 12 of 12 article fetches answered 200 (8 at 1.6 s, 1 after 90 s, 3 at 5 s; some of the URLs that 429'd).
- So 5 s spacing alone does not fix it. Untested: whether the loader's request headers (`Accept*`, `Cache-Control`, `Upgrade-Insecure-Requests`) or a shared origin limit cause it. No pacing or header change was made.
- If it persists, AC3 ("all 3 samples have text") can fail at QA. In the crawl a 429 does not lose rows at once (SRC-55 guard, SYS-62 transient strikes), but repeated 429s delay and can retire articles.

### Other notes
- AC4 (`run: 1`) waits for the first scheduled crawl after the merge.
- No "before" health line exists (the source was unregistered); the after line is above and was not posted to #653.
- If `div.article-content` ever drifts, the trafilatura fallback would keep the "Poin Penting" box; `check_crawlers.py` would report FALLBACK.

## QA post-merge AC3 -- HELD (AC4), 2026-12-15, audited 35433e1

Round not consumed (rule 12). No source or test edited; no database write; :8000 and Qdrant untouched. Audited dev 35433e1 (merged). Offline: no conflict markers, acceptance tamper diff empty, `ticket.py verify` 42 passed, `repo_rules.check_all('.') == []`, NEWS_L1/NEWS_L2 absent, tree clean.
- AC3 on dev: run 1 (16:22 WIB): `INFOBANKNEWS OK news 1/0 links 14 DTOs 3 detail 2/3 (3192ch)`, log `Failed to get ...?page=all. Status Code: 429`. Run 2 after 60 s (16:26 WIB): `INFOBANKNEWS OK news 1/0 links 14 DTOs 3 detail 3/3 (2673ch)`. Probe `--fail-on-url-keys` exit 0 (`1 branches listed, 0 dropped as soft, 1 crawled, 0 keyed by URL`).
- Classification: run 1's miss is the host's HTTP 429 burst limit, already diagnosed pre-merge (see Dev log); run 2 clean, so AC3 passes at this head. Not a blocker (rule 3: no reproducible failure). FOLLOW-UP none; AC4 watch for 429 stays as in round 1.
- AC4 HELD: first scheduled crawl after the merge (tonight 19:00 WIB). Held until: 2026-12-15.

VERDICT: HELD (AC4)

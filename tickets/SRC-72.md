# SRC-72 (#570) -- PIKIRANRAKYAT: sitemap-news.xml is behind a Cloudflare challenge (403, cf-mitigated) since the night of 2026-12-01; OK until 19:08 WIB, BROKEN at the 12-02 health check
Status: qa-passed (closed)
Round: 1 / 3
Red commit: n/a (no unit/integration AC)
Contract frozen: 2026-12-03

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | live: `venv\Scripts\python.exe scripts/experiments/probe_sitemap_ua.py --only PIKIRANRAKYAT` | Given prod, when it runs, then exit 0 and it prints, for `sitemap-news.xml` and `robots.txt`, the HTTP status and the `cf-mitigated` header under the bot UA and a browser UA (reuse SRC-71's extension if it landed first). | 2026-12-03: exit 0; both URLs 200, cf-mitigated=- under both UAs (SRC-71 had not landed; probe extended here) | yes |
| AC2 | run: 2 | Given the next two scheduled crawls, then each PIKIRANRAKYAT sitemap `crawl_log` row is either `completed` with `article_count` > 0, or `failed` with an `error_msg` containing `403`; none is `completed` with 0 and an empty note. | crawl_log 8868 sitemap completed 168 (12-02 00:14 UTC), 8923 sitemap completed 316 (12-02 12:05 UTC) | yes |
| AC3 | owner | Given AC1 and AC2, the owner decides: if the 403 held on both runs, re-register through a route `robots.txt` allows, retire PIKIRANRAKYAT (SRC-39), or follow what SRC-56 decides for TEMPO; if it cleared, close as a flap and record the probe table in EXPERIMENTS.md. | cleared: probe + crawl_log tables in EXPERIMENTS.md 2026-12-03 SRC-72 entry; owner 2026-12-03 (in session): "let's close as a flap" | yes |

## Verify
`venv\Scripts\python.exe scripts/experiments/probe_sitemap_ua.py --only PIKIRANRAKYAT`

## Out of scope
- Solving, bypassing or evading the Cloudflare challenge (rotating UAs, headless browsers, proxies); not an option.
- The 62 regional hosts that do not resolve (SRC-58, closed); TEMPO, TIRTO, BISNIS.
- The body extractor, the article filter, widening PIKIRANRAKYAT's sections (SRC-34 #124), a backfill of the gap.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | -- | Verify only checks exit 0. Mutants m1 (no `cf-mitigated` in a cell) and m2 (no `robots.txt` row) both exit 0; AC1 is checked by reading the printed fields, where both mutants fail | noted |

## QA log (newest first)
- 2026-12-03 QA round 1, PASS. AC3: the owner decided in session on 2026-12-03, "Okay then, let's close as a flap". The cleared branch's record, the probe table in EXPERIMENTS.md (entry 2026-12-03, SRC-72), is present. AC1/AC2 evidence is unchanged from the HELD check below.
- 2026-12-03 QA, HELD (AC3), round not consumed (rule 12). AC1: Verify exit 0. Under the bot UA (`NewsAggregatorBot/1.0`) and the browser UA, `robots.txt` and `sitemap-news.xml` are both 200 with `cf-mitigated=-`. Mutants m1/m2 break the printed fields. AC2: QA re-queried prod `crawl_log`. The first two sitemap rows after filing (12-01 23:08 UTC) are 8868, `completed` 168 (12-02 00:14 UTC), and 8923, `completed` 316 (12-02 12:05 UTC); pass. Also 8823 health_check `failed` "HTTP 403" (12-01 22:30) and 8983 health_check OK (12-02 22:30). AC3: no owner reply on #570 yet; the PM comment's "reads as close as a flap" is not the owner's decision. Diff: probe script + EXPERIMENTS.md + ledger only. No Out-of-scope file touched; the browser-UA column is measurement, not bypass. tests/unit: 5035 passed, 6 skipped (exit 0); tests/integration not run (no DB code or migration changed); no red commit, so no tampering check.

## Dev log (newest first, 1-3 lines per session)
- 2026-12-03 dev: block cleared (flap). probe_sitemap_ua.py now prints cf-mitigated and probes each host's robots.txt; EXPERIMENTS entry with probe + crawl_log tables. No crawler change.

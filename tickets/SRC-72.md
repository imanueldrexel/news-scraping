# SRC-72 (#570) -- PIKIRANRAKYAT: sitemap-news.xml is behind a Cloudflare challenge (403, cf-mitigated) since the night of 2026-12-01; OK until 19:08 WIB, BROKEN at the 12-02 health check
Status: in-qa
Round: 0 / 3
Red commit: n/a (no unit/integration AC)
Contract frozen: 2026-12-03

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | live: `venv\Scripts\python.exe scripts/experiments/probe_sitemap_ua.py --only PIKIRANRAKYAT` | Given prod, when it runs, then exit 0 and it prints, for `sitemap-news.xml` and `robots.txt`, the HTTP status and the `cf-mitigated` header under the bot UA and a browser UA (reuse SRC-71's extension if it landed first). | 2026-12-03: exit 0; both URLs 200, cf-mitigated=- under both UAs (SRC-71 had not landed; probe extended here) | yes |
| AC2 | run: 2 | Given the next two scheduled crawls, then each PIKIRANRAKYAT sitemap `crawl_log` row is either `completed` with `article_count` > 0, or `failed` with an `error_msg` containing `403`; none is `completed` with 0 and an empty note. | crawl_log 8868 sitemap completed 168 (12-02 00:14 UTC), 8923 sitemap completed 316 (12-02 12:05 UTC) | yes |
| AC3 | owner | Given AC1 and AC2, the owner decides: if the 403 held on both runs, re-register through a route `robots.txt` allows, retire PIKIRANRAKYAT (SRC-39), or follow what SRC-56 decides for TEMPO; if it cleared, close as a flap and record the probe table in EXPERIMENTS.md. | cleared: probe + crawl_log tables in EXPERIMENTS.md 2026-12-03 SRC-72 entry; owner's call | owner |

## Verify
`venv\Scripts\python.exe scripts/experiments/probe_sitemap_ua.py --only PIKIRANRAKYAT`

## Out of scope
- Solving, bypassing or evading the Cloudflare challenge (rotating UAs, headless browsers, proxies); not an option.
- The 62 regional hosts that do not resolve (SRC-58, closed); TEMPO, TIRTO, BISNIS.
- The body extractor, the article filter, widening PIKIRANRAKYAT's sections (SRC-34 #124), a backfill of the gap.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-03 dev: block cleared (flap). probe_sitemap_ua.py now prints cf-mitigated and probes each host's robots.txt; EXPERIMENTS entry with probe + crawl_log tables. No crawler change.

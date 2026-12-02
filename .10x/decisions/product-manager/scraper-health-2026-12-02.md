# scraper-health: 2026-12-02 health report (PM)

**Trigger:** the 12-02 health check: NEW PIKIRANRAKYAT BROKEN (`HTTP 403`), RECOVERED KUMPARAN (one-off 60 s timeout on 12-01), 5 known BROKEN (BISNIS 403, TEMPO 403, LIPUTAN6/MERDEKA/TIRTO `no branches parsed from sitemap`). OK 23 of 29.

**Finding:** the three "no branches parsed" outlets had no open ticket (their SRC-15/16/23/24/31 are closed; SRC-34 #124 is the scope widening, not a fix). Probed 2026-12-02 with the bot UA:
- LIPUTAN6: index 200, now `<section>/sitemap-news.xml` (+ archive); `bisnis/sitemap.xml` 404, `bisnis/sitemap-news.xml` 200 with 172 `<url>`. Pattern at `liputan_enam_crawler.py:38` matches nothing. BROKEN since 11-03.
- MERDEKA: index 200 (gzip, decoded fine), no `/uang/sitemap.xml`; one mixed `/sitemap-news.xml` + 14 section archives. BROKEN since 11-11.
- TIRTO: 403, `cf-mitigated: challenge`, Cloudflare, bot and browser UA; robots.txt 200. Same class as TEMPO SRC-56 #205. BROKEN since 11-24. Health note says `no branches parsed`, hiding the 403.

**Filed (owner asked, one each), not released:**
| ID | # | P | Shape |
|----|---|---|-------|
| SRC-69 | #567 | P2 | LIPUTAN6 pattern to `sitemap-news.xml`; unit x2, live check, run: 1 |
| SRC-70 | #568 | P2 | MERDEKA branch = `/sitemap-news.xml`, category per URL section, soft sections dropped; unit x2, live, run: 1 |
| SRC-71 | #569 | P3 | TIRTO probe + honest health note; AC3 owner: re-register via a robots.txt route, retire, or follow SRC-56. No challenge evasion |

**Added later (owner asked):** SRC-72 #570 (P2) PIKIRANRAKYAT: 403 with `cf-mitigated: challenge` for bot and browser UA and for robots.txt; `crawl_log` shows it working at 2026-12-01 19:08 WIB (252 listed, 139 fetched), so the block began overnight, before the 07:00 crawl; persistent or flap unknown. AC1 probe, AC2 `run: 2` (no silent completed-0 row), AC3 owner (route / retire / flap). Not released.

**2026-12-03 (owner): SRC-72 released** (`status: ready-for-dev`, ledger `tickets/SRC-72.md`). PM check of `crawl_log` first: the block lifted by the 07:00 WIB crawl on 12-02 (8868 sitemap 168 / 8881 full_text 94; 8923 sitemap 316 / 8936 full_text 161; 8983 health OK). These are the two crawls after the issue was filed (12-01 23:08 UTC), so AC2 looks met; AC3 is expected to be "close as a flap". Dev scope: AC1 probe table + EXPERIMENTS entry; no crawler change. Runs in parallel with SYS-273 (lane 1).

**2026-12-03 (owner): SRC-72 closed as a flap.** AC1 probe 200 with no `cf-mitigated` for both UAs, on `sitemap-news.xml` and `robots.txt`; AC2 8868/8923 completed 168/316; owner AC3 "close as a flap"; QA PASS. Lesson (EXPERIMENTS 2026-12-03): one day of Cloudflare 403 is not a reason to re-route or retire. Re-probe and read the next two crawl_log rows first.

**Open:** Release order and who works them is the owner's call; dev is on SYS-271.

**PM correction (same day):** my earlier "SYS-266 then SYS-260 next" was read from a stale handoff; SYS-266 already ran (cap 4 FAIL 163/200, LB 0.7657) and SYS-260 waits on the owner. Ledgers say `in-dev`, GitHub labels still say `ready-for-dev` (#550, #558).

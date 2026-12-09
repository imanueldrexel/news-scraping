# ADR-037: Ticker news is price-free, tagged deterministically, and served by a fast lane that never writes the corpus

**Status:** accepted (owner, 2026-11-30). This is the owner's revision 3. It incorporates revision 2, amendments A1–A2, review notes R1–R4 and research verdicts V1–V7, plus V8–V12 on revision 3 (end of file). D1 and D2 were decided by the owner on 2026-11-29.
**Deciders:** owner, CTO, architect, PM.
**Design:** `.10x/decisions/architect/ticker-news.md`. **Strategy:** `.10x/decisions/cto/ticker-news.md`.

## Context
- The owner wants the first revenue feature: retail IDX investors get a free daily post and a Telegram watchlist, and a freemium paid tier with alerts within an hour (`.10x/decisions/product-manager/ticker-news.md`).
- **Price data (research):** publishing price movers is licensed IDX "Display". It costs ~Rp 2.3M/mo plus a deposit and likely needs a PT. The project's price lake is Yahoo data for personal use only.
- **Today's pipeline is ~20 h from publication to ticker link:**
  - the crawl runs at 07:00/19:00;
  - extraction runs at 21:00;
  - each source loads ~2 min of models.
- **The LLM's ticker links are mentions, not aboutness:** 54.4% have a code anchor. False links seen: NATO the alliance, JSMR on toll traffic.
- **Movers often have no news:** 49% of top movers had no article that day.
- **Competitive positioning:** Stockbit, RTI Business, and free media channels already provide free headlines and prices. IDX Telegram alert products sell price, flow, and TA signals, with plans bought outside Telegram (V1):
  - **Invezgo** (`@invezgo_bot`, `docs.invezgo.com`): Telegram "Live Alert" starts on Basic at Rp 79,900/mo (Starter Rp 39,900 has no alerts); linked by pasting a bot-issued verification code into Integration Settings.
  - **DataSahamBot** (`datasaham.id`): linked from the app's "Link to Telegram" menu, then `/start` assigns one of 10 sharded personal bots (`DataSaham0Bot`–`9Bot`); Premium is an in-app purchase.
  - **BandarAlert** (`@bandaralert_ops_bot`, `bandaralert.com`): linked via `/connect` with a one-time token; free sign-up includes basic alerts, Pro is Rp 199,000 / 3 mo (~Rp 66.3k/mo, ex-11% PPN) via static QRIS.
  - The unmet gap is a **noise-filtered, deduplicated, event-classified watchlist news radar** in Telegram.

## Decision
1. **No price data in any ticker-news path (D1).**
   - The daily post ranks tickers by a smoothed coverage spike: $\text{score} = \frac{\text{outlets}_{\text{today}}}{\text{median}_{20\text{d}} + 1}$, with a hard floor of $\ge 2$ distinct Tier-A outlets to avoid zero-median division errors and single-outlet noise.
   - Movers appear only as the outlets' own recap articles, linked, never re-typed.
2. **A deterministic, evidence-tiered tagger with event badges:**
   - **Tier A (alertable):** the headline names the company (by code with finance context or by a multi-word alias) or has a code anchor in the lead.
   - **Tier F (fluff / analyst opinion):** headlines matching deterministic SEO/opinion patterns (`rekomendasi`, `saham pilihan`, `target harga`, `layak dikoleksi`, `prospek saham`) route to the digest and history page only, never instant alerts.
     - **Tier F wins over event badges (V2).** An F item keeps its badge in the digest and history.
     - A **story** still alerts when any member item is non-F Tier A, so a factual report from another outlet is never suppressed by an analyst piece on the same event.
   - **Tier M (mention):** history page only.
   - **Tier L (list article):** never alerted. An item is demoted when:
     - the ticker is absent from the headline and $\ge 3$ distinct tickers appear in the lead + first 2 paragraphs; or
     - $\ge 5$ distinct tickers appear in that opening, regardless of the headline; or
     - the headline is a market recap (`top gainer(s)` / `top loser(s)`) (V3).
     - **Exempt:** a headline carrying a `[SUSPENSI/UMA]` or `[RIGHTS ISSUE/PP]` badge, because a multi-ticker suspension list is material to each name.
   - **Deterministic event badges:** lightweight regex/keyword rules prepend high-materiality tags (`[DIVIDEN]`, `[LABA/LK]`, `[RIGHTS ISSUE/PP]`, `[SUSPENSI/UMA]`, `[M&A]`) and `[Paywall]` for gated portals (e.g., Kontan Insight, Bisnis Premium). `[INSIDER]` is dropped from v1 per E1b/V5 (only 35 historical headlines). Any badge failing E1b is dropped from v1 rather than loosened (Pasal 93 UU Pasar Modal guard).
     - **Scope (`[SUSPENSI/UMA]`, owner 2026-11-30, V9):** the badge covers every trading-status change: a suspension, a lifting (`cabut suspensi`, `suspensi dicabut`) and an UMA notice. It needs a tier-A ticker with finance context; e.g. "BGN Cabut Suspend SPPG" is not a stock.
       - E1b first counts tier-A positives across all sources and all history.
       - Below 73 positives, even a perfect sample cannot reach LB 0.95, so the badge is dropped from v1 as INSIDER was.
   - A corpus-built acronym-collision list. The LLM links are not used.
3. **A fast lane, separate from the corpus pipeline:**
   - Polls ~8 business portals through the fastest **verified** index per source: RSS/Atom where the source publishes one (only IDX Channel advertises one, 2026-11-30), the news sitemap otherwise (V4). Category-listing HTML scrapers are not built in v1; one is added only for a source whose sitemap fails E2. Coverage runs across **06:30–20:00 WIB**: a 5-min cadence from 07:00 to 17:30 WIB, to catch pre-market and post-close disclosures, and 15 min outside it.
   - Fetches and extracts text through the existing crawler classes, tags, groups stories, and dispatches via a rate-limited queue (~20–25 msg/sec with `429 Retry-After` backoff) supporting user quiet hours and daily caps.
   - Writes only its own tables, never `sitemaps`/articles/chunks/FAISS, and loads no models. Needs no run lock and runs on a 2–4 GB VPS.
   - Runs on the repo's Python 3.9 venv for now, because it imports the crawler classes (amendment A1). The repo-wide upgrade is DBT-87 #548.
   - Does not share or reuse fetches with the corpus crawl (amendment A2); revisit only if E2 records 403/429s from the 07:00 overlap.
4. **One alert per story:**
   - Items of the same ticker within 24 h merge on body MinHash (SYS-240's rule) or **normalized title Jaccard $\ge 0.45$** (after stripping Indonesian stopwords, ticker codes, company aliases, and currency/period boilerplate).
   - **Alert state machine (V2 compatibility; per user, V10):**
     - A story's `primary_item_id` is its **first non-F Tier A member**. It is null while the story holds only Tier F items, and such a story reaches the digest only.
     - When `primary_item_id` is set, every watcher gets the initial `sendMessage` with that headline, subject to their entitlement, quiet hours and daily cap.
     - Delivery state is per (user, story) in `deliveries` (`message_id`, `status`), never one story-wide `alert_sent` flag, because users' plans, quiet hours and caps differ.
     - An alert held for quiet hours is updated in place before it is first sent, so one message goes out at 06:30, not one per outlet.
     - Later outlets edit the user's message inside the 6 h edit window. After it, a new non-F member sends a new message.
   - **Edit guardrail:** cap visible appended outlets in `editMessageText` (e.g., top 5 outlets + `"+N sumber lainnya"`) to keep alerts scannable on mobile and well under Telegram's 4,096-character limit.
   - The merge precision and recall are gated (E4).
5. **No LLM text in v1** alerts or posts: `[EVENT BADGE]` + headline + outlet (+ `[Paywall]`) + time + link only.
6. **Payments (D2 — ToS-safe split):**
   - **Inside Telegram:** Telegram Stars subscriptions only.
   - **Outside Telegram:** Web checkout (Mayar: QRIS/VA/e-wallet) sold strictly on the web app as a web membership with Telegram as a linked notification channel (`/connect <token>`). No Mayar links or external checkout pitches are rendered inside the bot UI, avoiding Telegram Bot ToS §6.2 termination risk.
   - Free users get one 17:30 WIB digest (including a teaser of how many watchlist Tier-A alerts fired earlier that day); paid users get instant alerts.
7. **Hosting:** phase 1 on the PC; phase 2 moves only this lane to a small VPS, after a datacenter-IP crawl check (E3).

## Success Metrics & Gates

| Gate / Metric | Phase | Threshold | Scope & Notes |
| :--- | :--- | :--- | :--- |
| **E1 (Tagging)** | Pre-launch | Tier-A precision Wilson LB $\ge 0.95$; Recall $\ge 0.75$ | OPS-53 material single-ticker panel (ADR-035). Tier F precision reported with no hard bar. If Tier L drags recall $< 0.75$, adjust L threshold. |
| **E1b (Event Badges)** | Pre-launch | Per-badge precision Wilson LB $\ge 0.95$ on **150 positives** per badge (allows $\le 2$ errors); else the badge is dropped | **Measured (SYS-278 #586, 2026-12-06, frozen Arm B', `seed=20261204`, guide sha256 `1673913d...39ab`, calibrated `0.960` / $\kappa=0.920$):** **KEEP `['SUSPENSI/UMA']`** (`148/150`, 2 failures, Wilson LB **`0.9527`**, supply `189` = `30` `clear_A` + `159` verified ambiguous); **DROP `['DIVIDEN', 'LABA/LK', 'RIGHTS ISSUE/PP', 'M&A']`** (`DIVIDEN` `125/150` LB `0.7655` on supply `664`; `LABA/LK` `130/150` LB `0.8030` on supply `1,474`; `RIGHTS ISSUE/PP` `140/150` LB `0.8816` on supply `293`; `M&A` `104/150` LB `0.6155` on supply `560`), plus **`INSIDER`** dropped from v1. Kept badges for v1: **`[SUSPENSI/UMA]`** (plus `[Paywall]` URL tag). Pasal 93 guard (V5). |
| **E2 (Source Freshness)** | Pre-build | Listing lag p90 $\le 30$ min across sources holding $\ge 80\%$ Tier-A vol | **Verdict (SYS-276, 2026-12-04): E2 FAIL** — 5/8 passing = 53.50% (1,522/2,845 Tier-A across all 29 registered sources, Nov 2026): KOMPAS 8.1/7.5 (7.17%), CNBC 9.3/8.4 (7.73%), KONTAN 12.3/11.9 (20.63%), IDXCHANNEL 13.4/12.5 (16.49%), BERITASATU 15.0/15.3 (1.48%). Failing: WARTAEKONOMI 1,170.9/1,184.3 min (6.68%); UNMEASURED (0 joined in `sitemaps.published_at`): INVESTORID (16.66%), EMITENNEWS (4.08%). Pending owner decision (AC5). Reports: `reports/sitemap_freshness_2026-11-30.json`, `2026-12-01.json`. |
| **E3 (VPS Crawl)** | Pre-Phase 2 | Every fast-lane source HEALTHY in `check_crawlers.py --sample-size 3` from the VM, **and 0 HTTP 403/429** over a 2 h poll at a 5-min cadence | Replaces "acceptable rate", which no one can check (V6, OPS-50). |
| **E4 (Story Merge)** | Pre-launch | Merge precision Wilson LB $\ge 0.90$ **and** duplicate-collapse recall $\ge 0.70$ (owner decision, V8) | OPS-53 same-story pairs; prevents both false collapses across distinct intraday events and trivial 0%-merge passes (OPS-50). Body MinHash + normalized title Jaccard $\ge 0.45$. **Verdict (SYS-295 #608, 2026-12-07, Nov 2026 dev draw `data/ticker_eval/e4_dev_20261207.json`, `seed=20261207`, guide sha256 `ff3c0f3b...733f`, panel calibrated `1.000` / $\kappa=1.000$ on 53 constructed anchors): E4 FAIL** — no config meets either bar. Best precision LB `0.7882` (`tau=0.55`, `45/51`); best recall `0.2884` (`tau=0.30`, 95% CI `[0.2267, 0.3592]`); MinHash-only `7/7` but recall `0.0133`. 43 of 48 wrong merges are ANTM's daily gold/silver-price articles; about half of the unmerged within-24 h same-ticker pairs (`99/200`) are the same story under different titles and bodies. Spend `$0.1132` `eval:`. **Method search (SYS-297 #610, 2026-12-07, same frozen draw + cached panel verdicts, `qwen3.8-flash` fail-closed judge, prompt sha256 `a5d67161a304...`): E4 SEARCH VERDICT: FAIL** — Arm A (`qwen3.8-flash` alone): `250/267` (weighted `0.9165`), Wilson LB `0.8773`, recall `0.9928` (`[0.9661, 0.9985]`, `n_eff 176.6`); Arm B (recurring-series exclusion + MinHash fast-path + `qwen3.8-flash`): `249/263` (weighted `0.9212`), Wilson LB `0.8825`, recall `0.9909` (`[0.9631, 0.9978]`, `n_eff 176.6`, `0` fail-closed, monthly est. `1,892` calls / `~$0.1432/mo`). Spend `$0.0303` `eval:`. 9/14 Arm B wrong merges are strict-AND panel splits and 5/14 are multi-topic/consequence corporate pairs. No `e4_t4_frozen.json`; awaits owner decision. **B' (SYS-299 #613, 2026-12-09, owner-chosen strict-merge prompt + high-confidence gate on Arm B, fresh disjoint Nov draw `data/ticker_eval/e4_dev_b_prime_20261208.json`, `seed=20261208`, `0/400` key overlap with the SYS-297 draw, prompt sha256 `643ebaced8f2...`): E4 B' VERDICT: PASS** — `232/233` (`M` 147/148, `N` 85/85; weighted `0.9979`), Wilson LB `0.9796` (`n_eff 161.5`), recall `0.8946` (`[0.8406, 0.9318]`, `n_eff 176.3`), `328` judge calls (`66` recurring skipped, `6` MinHash fast-path), `0` fail-closed; the judge made no wrong merge, the one false merge is a MinHash fast-path re-lead of a recycled GOTO body. Monthly est. `1,892` calls / `~$0.1649/mo`. Spend `$0.0990` `eval:` (cap `$0.25`). **FROZEN FOR T4: B'** (`data/ticker_eval/e4_t4_frozen.json`). |
| **E5 (Recap Coverage)** | Pre-T6 | No bar: union share of IDX trading days with an outlet top-gainer/loser recap headline by 17:30 WIB; $\ge 0.80$ makes the recap line a fixed element of the 17:30 post, else optional (M8) | **Measured (SYS-296 #609, 2026-12-07, $0 SQL, trading days 2026-11-02..2026-12-04 = 25, weekdays minus IDX holidays): E5 RECOMMENDATION: FIXED.** Union by 17:30 WIB on **16/16** measurable days (`1.000`); KONTAN `14/16` (`0.875`, ~16:08), IDXCHANNEL `11/16` (`0.688`, 16:16-17:51), BERITASATU `1/16`. Earliest recap of the day p50 `16:08`, p90 `17:11` WIB; 2 recaps after 17:30. The 9 days before 11-16 have a recap every day but no stored `published_at`, so they are left out (counting them as misses: `16/25` = `0.64`). Weekly (`sepekan`/`pekan ini`), session-I and monthly lists are not daily recaps. |
| **Live Latency SLO** | Post-launch | `T_telegram_sent - T_portal_published` $< 60$ min (p95) | Tracks live paid promise against portal CDN caching (separate from pre-build E2). |
| **Alert Fatigue** | Post-launch | 1–5 median alerts/user/day; track `403 Forbidden` block rate | Primary churn/noise proxy. |
| **Funnel Health** | Post-launch | 24 h activation ($\ge 3$ tickers); 17:30 digest CTR; upgrade teaser CTR; **2% paid target** | PM leading-indicator target lowered from 5% to 2% (R4). |

## Alternatives rejected
- **License IDX EOD now:** costs exceed the goal until ~50+ payers, needs a PT, and the movers post would mostly read "no news".
- **Use the Yahoo lake:** breaches personal-use terms in a paid product.
- **Run the existing crawl hourly:** model loads alone take ~2 min per source $\times$ 27 sources; it collides with the run lock and FAISS writers.
- **Have the fast lane insert `sitemaps` rows:** two writers on the SYS-29 dedup key, and it cannot move off the PC.
- **Alert on LLM links:** mention-level precision, and a 13 h median lag.
- **Market-hours-only polling (09:00–16:00 WIB):** misses pre-market (07:00–08:55) and post-close (16:00–20:00) corporate news windows where paid urgency is highest.
- **Render Mayar checkout links inside the bot behind a kill switch:** asymmetric risk—Telegram ToS §6.2 enforcement can terminate the bot token without warning, permanently severing all user `chat_id`s.
- **The `python-telegram-bot` framework:** ~10 commands do not justify a heavy framework; plain async HTTPS with rate-limiting mirrors `notify_telegram.py`.
- **A 16 GB VPS for everything:** Rp 1.35–1.75M/mo for parts the product does not need.

## Consequences
- The product runs at $0 LLM and ~Rp 0.45M/mo of VPS in phase 2. Assuming a conservative 0.5%–2.0% B2C free-to-paid conversion band, hitting 51 payers is a distribution problem requiring **~2,500–10,000 free watchlist users** (up from the initial 1,000–2,400 estimate).
- Sending headline + outlet + link only (no LLM summaries) acts as a strong copyright-risk shield against Indonesian publishers.
- `/saham` pages become public only on the VPS; the RAG UI stays private.
- The design is reversible except the channel's brand, Stars subscriptions, and the PSE/NIB identity.
- **v1.5 follow-up:** evaluate licensing/sourcing primary IDX corporate disclosures (`Keterbukaan Informasi`) as a faster, 100%-deterministic moat once distribution is validated.

## Amendments (owner, 2026-11-30)
- **A1, Python:** the fast lane stays on the repo's Python 3.9 venv for now.
  - It imports `Crawler.get_news_in_bulk`, `Crawler._fetch_news_details` and `RequestsPageLoader`; a 3.12 rewrite would lose the per-source fixes.
  - The whole repo moves off 3.9 as one migration: DBT-87 #548.
- **A2, no crawl reuse:** the corpus crawl neither skips nor reuses fast-lane fetches.
  - Measured: the fast lane adds $< 1\%$ of the crawl's requests, ~100 article fetches a day.
  - Reuse would need stored bodies and a cross-machine read in phase 2.
  - Revisit only if E2 records 403/429 from the 07:00 overlap.

## CTO review notes (2026-11-30, resolved)
- **R1, competitor names:** **verified (V1).** Invezgo (`@invezgo_bot`, Basic Rp 79.9k/mo), DataSahamBot (`DataSaham0Bot`–`9Bot`), and BandarAlert (`@bandaralert_ops_bot`, Pro Rp 199k/3 mo via static QRIS, `/connect`) are all live. That competitors bill outside Telegram shows a market pattern; it is not a reading of Telegram ToS §6.2.
- **R2, latency gate:** E2 remains a pre-build gate (p90 $\le 30$ min across $\ge 80\%$ Tier-A volume on **news sitemaps**, with IDX Channel's RSS compared separately when adopted); live E2E p50/p95 is a separate post-launch SLO.
- **R3, E1 bars:**
  - E1b: per-badge Wilson LB $\ge 0.95$ on 150 positives per badge, for Pasal 93 compliance (V5).
  - Tier F wins over badges, with a story-level alert rule (V2).
  - Tier L: the owner's multi-company rule plus a recap rule (V3).
- **R4, conversion band:** aligned PM leading-indicator target from 5% to 2% to match the conservative 0.5%–2.0% planning band (global freemium median 2.1%, RevenueCat 2025/26).

## CTO research verdicts on the owner's revision 2 (2026-11-30)
Evidence: `EXPERIMENTS.md` 2026-11-30 "ADR-037 revision 2 check". Script: `scripts/experiments/probe_tier_rules.py` (8 fast-lane sources, `posted_at` 2026-09-01..11-28: 92,118 articles, 5,354 headline-anchored); `scripts/experiments/probe_rss_feeds.py`; web searches.

| # | Owner change | Verdict | Evidence |
| :--- | :--- | :--- | :--- |
| V1 | Three named bots, billed outside Telegram with `/connect` | **Accepted, verified** | Invezgo (`@invezgo_bot`) Basic Rp 79.9k is the cheapest plan with Telegram alerts (Starter Rp 39.9k has none), linked via bot verification code in Integration Settings. DataSahamBot links from the app menu (`DataSaham0Bot`–`9Bot`) and bills in-app. BandarAlert (`@bandaralert_ops_bot`) links via `/connect` with free basic alerts and Pro Rp 199k/3 mo via static QRIS (+11% PPN at checkout; receipt screenshot, manual check). It also sells inside the bot (`/upgrade` -> QRIS). Re-verified on the vendors' docs 2026-11-30 (V11). |
| V2 | Event badges override Tier F | **Declined; replaced by a story-level rule (owner confirmed 2026-11-30)** | The motivating case does not occur: 1 headline in 3 months has "rekomendasi" + RUPS/dividen, and it is an analyst list ("Ini Rekomendasi AMMN, VIVA, MDIA, dan SMAR"). Precedence would promote 22 of 193 F headlines, and they are analyst projections ("Target Harga Dipangkas", "CGS Sekuritas Proyeksi Laba GOTO"): opinion as instant alerts, the riskier direction. |
| V3 | Tier L: absent-from-headline + $\ge 3$, or $\ge 5$ | **Accepted, plus a recap rule** | The old rule ($\ge 3$ in the opening) demoted 17.7% of 6,420 pairs, including material multi-company news ("Ini 3 Emiten yang Disuspensi BEI", "OJK Bongkar Manipulasi Saham HOMI, SAMF, dan SMDM"). The new rule alone demotes 0.9% but lets "10 Saham Top Gainer ... Ada OASA dan TOBA" alert. Adding top gainer/loser headlines demotes 6.1%. "N saham" was rejected: "261 Saham" there means shares, and the HSC/MSCI lists are material. |
| V4 | "Fastest pollable index: RSS, category listing, or sitemap" | **Accepted for RSS; category listing deferred** | Only IDX Channel advertises a feed (10 items, newest 3 min old at 06:03). The other 7 advertise none. Listing pages would be 7 new HTML parsers with no SRC history; E2 decides whether any sitemap is too slow. |
| V5 | E1b $\ge 75$ positives "to avoid small-n failures" | **Declined in its reasoning; $n = 150$** | Wilson at 95%: $n = 75$ allows 0 errors (LB 0.951), $n = 100$ allows 0, $n = 120$ allows 1, $n = 150$ allows 2. INSIDER has 35 headlines ever (max LB 0.90): it cannot pass and is dropped from v1. |
| V6 | E3 "acceptable 403/429 rate" | **Made checkable** | A bar must be observable (`.claude/qa-rules.md`, OPS-50). Now: all HEALTHY + 0 403/429 in a 2 h poll. |
| V7 | Live SLO p95 $< 60$ min; A2 restated; 2% target | **Accepted** | p95 is stricter than the design's p90 and consistent with the E2 gate. E2 stores every first sighting, so p95 is computed from the same files. |

## Verdicts on the owner's revision 3 (2026-11-30, CTO + architect)
| # | Owner change | Verdict | Evidence |
| :--- | :--- | :--- | :--- |
| V8 | E4: merge precision LB >= 0.90 + collapse recall >= 0.70 | **Accepted (owner decision; trade-off recorded)** | The recall bar is new and good: "never merge" can no longer pass. On precision the CTO recommended 0.95. A false merge turns a new event into a silent edit (Telegram edits never notify); at ~20-50 merges/day, 0.90 could hide ~2-5 events/day across users. The owner accepted that risk for fewer duplicate alerts. Revisit if post-launch feedback reports missed events. |
| V9 | SUSPENSI/UMA scope note | **Resolved (owner): all status changes, supply measured first** | All-history SUSPENSI/UMA headlines: 64 suspensions, 13 UMA notices, 12 lifts, plus non-stock hits ("BGN Cabut Suspend SPPG"). A zero-error pass needs n >= 73 (n/(n+3.84) >= 0.95). Only ~40 tier-A positives exist in 3 months on the 8 sources. |
| V10 | Alert state machine (`alert_sent = false`, no `message_id`) | **Accepted, restated per user (architect)** | A single story-level flag cannot hold different users' quiet hours, caps and plans. The design's `deliveries(tg_user_id, story_id, kind, message_id)` already carries the per-user state; the story only stores `primary_item_id`. |
| V11 | Competitor facts marked verified | **Accepted: verified** | docs.invezgo.com Telegram Notification (`@invezgo_bot`; `/connect` issues a code pasted in Integration Settings; Basic Rp 79.9k). bandaralert.com/pricing + /docs/getting-started (`@bandaralert_ops_bot`, `/connect KODE`, Rp 199k/3 mo + PPN 11%, QRIS with receipt upload, `/upgrade` in the bot). The 2026-11-29 research had not reached these pages. |
| V12 | Edit guardrail (top 5 outlets + "+N sumber lainnya") | **Accepted** | Keeps alerts scannable and under the 4,096-character message limit. |


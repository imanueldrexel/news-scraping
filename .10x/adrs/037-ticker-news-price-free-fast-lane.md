# ADR-037: Ticker news is price-free, tagged deterministically, and served by a fast lane that never writes the corpus

**Status:** accepted (owner, 2026-11-30): the owner's revision of the 2026-11-29 proposal, with amendments A1-A2 (owner) and review notes R1-R4 (CTO) at the end. D1 and D2 were decided by the owner on 2026-11-29.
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
- **Competitive positioning:** Stockbit, RTI Business, and free media channels already provide free headlines and prices, while Telegram bots like BandarAlert and DataSahamBot focus on flow/TA signals. The unmet gap is a **noise-filtered, deduplicated, event-classified watchlist news radar** in Telegram.

## Decision
1. **No price data in any ticker-news path (D1).**
   - The daily post ranks tickers by a smoothed coverage spike: $\text{score} = \frac{\text{outlets}_{\text{today}}}{\text{median}_{20\text{d}} + 1}$, with a hard floor of $\ge 2$ distinct Tier-A outlets to avoid zero-median division errors and single-outlet noise.
   - Movers appear only as the outlets' own recap articles, linked, never re-typed.
2. **A deterministic, evidence-tiered tagger with event badges:**
   - **Tier A (alertable):** the headline names the company (by code with finance context or by a multi-word alias) or has a code anchor in the lead.
   - **Tier F (fluff / analyst opinion):** headlines matching deterministic SEO/opinion patterns (`rekomendasi`, `saham pilihan`, `target harga`, `layak dikoleksi`, `prospek saham`) route to the digest and history page only, never instant alerts.
   - **Tier M (mention):** history page only.
   - **Tier L (list article):** never alerted; detected by $\ge 3$ distinct tickers in the lead + first 2 paragraphs (not headline alone).
   - **Deterministic event badges:** lightweight regex/keyword rules prepend high-materiality tags (`[DIVIDEN]`, `[LABA/LK]`, `[RIGHTS ISSUE/PP]`, `[SUSPENSI/UMA]`, `[M&A]`, `[INSIDER]`) and `[Paywall]` for gated portals (e.g., Kontan Insight, Bisnis Premium).
   - A corpus-built acronym-collision list. The LLM links are not used.
3. **A fast lane, separate from the corpus pipeline:**
   - Polls ~8 business portals (preferring RSS/Atom feeds where available) across **06:30–20:00 WIB** (5-min cadence during 07:00–17:30 WIB to capture pre-market and post-close disclosures; 15-min cadence outside).
   - Fetches and extracts text through the existing crawler classes, tags, groups stories, and dispatches via a rate-limited queue (~20–25 msg/sec with `429 Retry-After` backoff) supporting user quiet hours and daily caps.
   - Writes only its own tables, never `sitemaps`/articles/chunks/FAISS, and loads no models. Needs no run lock and runs on a 2–4 GB VPS.
   - Runs on the repo's Python 3.9 venv for now, because it imports the crawler classes (amendment A1). The repo-wide upgrade is DBT-87 #548.
4. **One alert per story:**
   - Items of the same ticker within 24 h merge on body MinHash (SYS-240's rule) or **normalized title Jaccard $\ge 0.45$** (after stripping Indonesian stopwords, ticker codes, company aliases, and currency/period boilerplate).
   - Later outlets edit the paid alert; they do not send a new one.
   - The merge precision is gated (E4).
5. **No LLM text in v1** alerts or posts: `[EVENT BADGE]` + headline + outlet (+ `[Paywall]`) + time + link only.
6. **Payments (D2 — ToS-safe split):**
   - **Inside Telegram:** Telegram Stars subscriptions only.
   - **Outside Telegram:** Web checkout (Mayar: QRIS/VA/e-wallet) sold strictly on the web app as a web membership with Telegram as a linked notification channel (`/connect <token>`). No Mayar links or external checkout pitches are rendered inside the bot UI, avoiding Telegram Bot ToS §6.2 termination risk.
   - Free users get one 17:30 WIB digest (including a teaser of how many watchlist Tier-A alerts fired earlier that day); paid users get instant alerts.
7. **Hosting:** phase 1 on the PC; phase 2 moves only this lane to a small VPS, after a datacenter-IP crawl check (E3).

## Success Metrics & Gates
- **Tagging quality (OPS-53 / ADR-035):** Tier-A precision Wilson LB $\ge 0.95$ **and** Tier-A recall $\ge 0.75$ on material single-ticker articles before any alert ships.
- **Deduplication (E4):** Story merge precision gated on OPS-53 to prevent both duplicate spam and false merges across distinct intraday events.
- **End-to-end latency:** Track `T_telegram_sent - T_portal_published` (p50 and p95) to verify the <1 hour paid promise against portal CDN caching delays.
- **Alert fatigue:** Target 1–5 median alerts/user/day; monitor Telegram `403 Forbidden` bot-block rate as the primary churn/noise proxy.
- **Funnel health:** Track 24 h activation (% of `/start` users adding $\ge 3$ tickers), 17:30 digest link CTR, and upgrade teaser CTR.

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
- The product runs at $0 LLM and ~Rp 0.45M/mo of VPS in phase 2. Assuming a realistic 0.5%–2.0% B2C free-to-paid conversion band, hitting 51 payers is a distribution problem requiring **~2,500–10,000 free watchlist users** (up from the initial 1,000–2,400 estimate).
- Sending headline + outlet + link only (no LLM summaries) acts as a strong copyright-risk shield against Indonesian publishers.
- `/saham` pages become public only on the VPS; the RAG UI stays private.
- The design is reversible except the channel's brand, Stars subscriptions, and the PSE/NIB identity.
- **v1.5 follow-up:** evaluate licensing/sourcing primary IDX corporate disclosures (`Keterbukaan Informasi`) as a faster, 100%-deterministic moat once distribution is validated.

## Amendments (owner, 2026-11-30)
- **A1, Python:** the fast lane stays on the repo's Python 3.9 venv for now.
  - It imports `Crawler.get_news_in_bulk`, `Crawler._fetch_news_details` and `RequestsPageLoader`; a 3.12 rewrite would lose the per-source fixes.
  - The whole repo moves off 3.9 as one migration: DBT-87 #548.
- **A2, no crawl reuse:** the corpus crawl neither skips nor reuses fast-lane fetches.
  - Measured: the fast lane adds < 1% of the crawl's requests, ~100 article fetches a day.
  - Reuse would need stored bodies and a cross-machine read in phase 2.
  - Revisit only if E2 records 403/429 from the 07:00 overlap.

## CTO review notes (2026-11-30)
- **R1, competitor names:** "BandarAlert" and "DataSahamBot" were not found by the 2026-11-29 research (`reports/Ticker news feasibility Indonesia.md`, which found Invezgo's price/TA Telegram alerts). Treat them as unverified until checked.
- **R2, the latency gate stays a gate:** E2 = sitemap listing lag p90 <= 30 min for the sources holding >= 80% of tier-A volume, measured 2026-11-30 and 2026-12-01, 06:30-20:00 WIB (`reports/sitemap_freshness_<date>.json`). The end-to-end p50/p95 above is the live SLO after launch, not a substitute for the pre-build gate.
- **R3, bars added to E1 (proposal, owner may veto):**
  - **Event badges:** a wrong badge is a misleading statement (Pasal 93), so each badge's precision is measured on the judge panel with the tier-A draw. Bar: Wilson LB >= 0.95. A badge that fails is dropped from v1, not loosened.
  - **Tier F routing:** precision is reported, with no bar, because a misroute only delays an item to the digest.
  - **Tier L rule (>= 3 tickers in the lead + first 2 paragraphs):** it is checked by the recall bar. Multi-company stories (three banks' results) must not fall into L wholesale; if recall < 0.75 because of L, the threshold moves.
- **R4, conversion band:** the 0.5-2.0% band in Consequences is the owner's conservative assumption (the 2026-11-29 research cites a 2.1% global freemium median, RevenueCat 2025/26). The PM's 5% leading-indicator target is lowered to 2% to match.


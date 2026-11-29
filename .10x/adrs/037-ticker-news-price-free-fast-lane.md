# ADR-037: Ticker news is price-free, tagged deterministically, and served by a fast lane that never writes the corpus

**Status:** proposed (2026-11-29). D1 and D2 were decided by the owner on 2026-11-29; the rest awaits the owner's alignment.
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

## Decision
1. **No price data in any ticker-news path (D1).**
   - The daily post ranks tickers by a coverage spike (distinct outlets with tier-A stories vs their 20-day median).
   - Movers appear only as the outlets' own recap articles, linked, never re-typed.
2. **A deterministic, evidence-tiered tagger:**
   - Tier A (alertable): the headline names the company, by code with finance context or by a multi-word alias; or a code anchor in the lead.
   - Tier M (mention): the history page only.
   - Tier L (list article): never alerted.
   - A corpus-built acronym-collision list.
   - The LLM links are not used.
   - Gate: tier-A precision Wilson LB >= 0.95 on the OPS-53 judge panel before any alert ships (ADR-035).
3. **A fast lane, separate from the corpus pipeline:**
   - It lists ~8 business portals every 5 min in market hours, fetches and extracts text through the existing crawler classes, tags, groups stories, and dispatches.
   - It writes only its own tables, never sitemaps/articles/chunks/FAISS, and loads no models. So it needs no run lock and can run on a 2-4 GB VPS.
4. **One alert per story:**
   - Items of the same ticker within 24 h merge on body MinHash (SYS-240's rule) or title Jaccard >= 0.35.
   - Later outlets edit the paid alert; they do not send a new one.
   - The merge precision is gated (E4).
5. **No LLM text in v1** alerts or posts: headline + outlet + time + link only.
6. **Payments (D2):**
   - Telegram Stars subscriptions inside the bot.
   - Web checkout (Mayar) outside it, linked by a one-time code, behind a `WEB_CHECKOUT` kill switch. The owner accepts the Telegram ToS 6.2 risk.
   - Free users get one 17:30 digest; paid users get instant alerts.
7. **Hosting:** phase 1 on the PC; phase 2 moves only this lane to a small VPS, after a datacenter-IP crawl check (E3).

## Alternatives rejected
- **License IDX EOD now:** costs exceed the goal until ~50+ payers, needs a PT, and the movers post would mostly read "no news".
- **Use the Yahoo lake:** breaches personal-use terms in a paid product.
- **Run the existing crawl hourly:** model loads alone take ~2 min per source × 27 sources; it collides with the run lock and FAISS writers.
- **Have the fast lane insert `sitemaps` rows:** two writers on the SYS-29 dedup key, and it cannot move off the PC.
- **Alert on LLM links:** mention-level precision, and a 13 h median lag.
- **The python-telegram-bot framework:** ~10 commands do not justify a new dependency on Python 3.9; plain HTTPS like `notify_telegram.py`.
- **A 16 GB VPS for everything:** Rp 1.35-1.75M/mo for parts the product does not need.

## Consequences
- The product runs at $0 LLM and ~Rp 0.45M/mo of VPS in phase 2. The revenue goal becomes a distribution problem: ~1,000-2,400 free watchlist users for 51 payers.
- A second crawler process hits 8 portals during the 07:00 crawl. E2 records 403/429 per host, and the fast lane backs off per host.
- `/saham` pages become public only on the VPS; the RAG UI stays private.
- The design is reversible except the channel's brand, Stars subscriptions, and the PSE/NIB identity.

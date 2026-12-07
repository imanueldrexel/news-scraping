# ticker-news — "why it moved" + watchlist for retail IDX investors

**Status:** owner aligned 2026-11-29 (scope B). **Starts after the entity-timeline research lane** (owner: "Timeline first"). P1.
First revenue feature of the project (monetization was deferred in `../cto/llm-budget.md`, 2026-10-12).

## How we got here (owner interview, 2026-11-29)
| Question | Owner answer |
|---|---|
| Where does money come from? | Not sure, explored |
| What work will you do? | Build + grow an audience; **no sales** (B2B ruled out) |
| Reader | **Retail IDX investor** |
| Sharpest pain | All four: why it moved / missing news / who's behind it / hype vs real -> one product on one ticker feed |
| Lead hook | **"Why it moved" to confirm + watchlist** |
| Revenue model | **Freemium subscription** |
| Alert freshness | **Within ~1 hour** (hourly crawl in market hours) |
| Goal | **Cover costs first** |
| Channels | Telegram, web (SEO), X, Threads/IG: all, phased |
| Hosting | **PC for MVP, VPS before the first charge** |
| Content line | **Facts + links only** |
| Priority vs timeline lane | **Timeline first** |

## Problem statement
Retail IDX investors find out late, or never, which news is behind a stock move or touches their holdings, because coverage is split across ~30 portals; today they piece it together from Stockbit streams, Telegram groups and reading portals by hand.

## Evidence the data supports it (live DB, 2026-11-29)
- 944 listed companies with tickers; in 2026-11-01..28, **733 tickers** had >= 1 linked article, 434 >= 5, 179 >= 20, 45 >= 100; ~325 ticker-linked articles/day (`entity_mentions` x `entities.ticker`). EXPERIMENTS.md 2026-11-29 "ticker coverage".
- Top: ANTM 1,155, BBRI 999, BBCA 763, BMRI 689, TLKM 534 ... **BUMI 236 (also the common noun "bumi"): precision is unmeasured.**
- Daily price bars per ticker in the price lake (`PRICE_LAKE_DIR`, SYS-120); IHSG gaps are fixed at source (springboard#45).

## Scope B (recommended, aligned), in order
1. **Gate (P0):** ticker-link precision >= 0.95 at the Wilson lower bound on the alert feed, measured by the OPS-53 judge panel on a dev draw (ADR-035), *before* any build ticket ships. A failure starts a method search (owner 11-23), not a fallback.
2. **Free MVP (P0):**
   - Hourly crawl 08:00-16:00 WIB on the business-heavy portals + extraction of new articles (the same daily volume extracted earlier, so the LLM cost barely moves).
   - Daily after-close "why it moved" post: top movers (from price bars) + each one's linked articles in the window before the move, or **"no news found"**. Published to a Telegram channel and public `/saham/<TICKER>` pages on the web UI.
   - Watchlist bot on Telegram: free = ~3 tickers, digest after the close.
3. **Paid tier (P1)** switched on at ~200 watchlist users: Rp 49-99k/month (price is the owner's call), unlimited tickers, alerts within an hour, history. Move to a VPS before the first charge.
4. **Channels (P1/P2):** Telegram + web first (free, owned); Threads/IG and X next. X is pay-per-use: about $0.015 per plain post vs ~$0.20 per post with a URL (third-party figures, check developer.x.com), so X posts carry no links.

## User stories
- P0: As a retail investor, after the close I want today's biggest movers with the news behind each (or "no news found"), so I know which moves were real.
- P0: As a retail investor, I want to add my tickers to a Telegram bot and hear within an hour when any portal reports on them, so I stop checking five sites.
- P1: As a paying user, I want unlimited tickers and history, so it covers my whole portfolio.
- P2: As a retail investor, I want "why it moved" on Threads/X, so I see it where I already read about stocks.

## Success criteria
- **Goal:** MRR >= Rp 2M (covers LLM + VPS) within 6 months of the paid launch.
- **Gate:** ticker-link precision LB >= 0.95 (above).
- **Leading:**
  - Telegram channel: 1,000 subscribers in 3 months of the free launch.
  - 200 watchlist users (this is the paid-tier trigger).
  - Free-to-paid conversion >= 5%.
  - Alert latency p90 <= 60 min, 08:00-16:00 WIB.
  - LLM + hosting <= revenue from paid month 1.
- Each becomes a `live:` AC in the bounded tickets; nothing rests on an owner hand check.

## Content guardrails (owner: facts + links only)
- Price move, headline, outlet, time, link, and a 1-2 line summary in our own words.
- "No news found" when there is none.
- Never buy/sell/target/sentiment, never full article text, a disclaimer on every post (OJK: advice is a licensed activity).

## Not building
B2B or sales; analysis, sentiment or recommendations; intraday prices; alerts faster than 15 min; a mobile app; email. Hype-vs-real check and "who's behind it" (group/holder) are scope C, decided after paid numbers exist (the entity-links relations stopped at G2).

## Prioritization
- P0: gate, hourly crawl, why-it-moved post + `/saham` pages, free watchlist.
- P1: paid tier + payments, VPS, Threads/X.
- P2: IG cards.
- P3 (scope C): hype check, who's-behind-it.

## Risks (and the early signal)
1. Ticker precision (BUMI = "earth"): the gate.
2. Many moves have no news: show it honestly; track the share of top movers with >= 1 linked article.
3. Price lake freshness after the close and its gaps: the post's run time depends on the lake update.
4. PC uptime: free users only until the VPS move.
5. Payments: Midtrans/Xendit may need a business entity; owner decision before paid.
6. Stockbit already shows per-ticker news: our edge is 30 portals merged per story, the "no news" signal, Telegram-native alerts. The conversion metric shows early if that isn't enough.
7. Portal load from hourly crawling: per-host gates (SYS-66/70) stay; tighten per host from measurements.

## Open owner decisions (before the paid launch, not before design)
- Price point (Rp 49k vs 99k) and the free-ticker limit.
- Payment provider / legal entity.
- Product name.

## 2026-11-29 (later): scope amended after the CTO/architect feasibility round (ADR-037, proposed)
- **D1 (owner): price-free v1.** The daily post is "Saham paling ramai diberitakan hari ini": a coverage spike, with outlet top-gainer recaps linked. It shows no price or %.
  - The paid promise stays the watchlist.
  - The IDX EOD licence is reviewed when MRR > ~Rp 4M.
  - Measured: 49% of top movers had no article that day, so the movers post would have mostly said "no news".
- **D2 (owner): both payment paths:** Stars in the bot, Mayar web checkout outside it. The ToS 6.2 risk on the web path is accepted, with a kill switch.
- **D7 (CTO proposal, owner may veto): no LLM summary in v1 alerts and posts.** Headline + outlet + time + link only (Pasal 93 exposure).
- **Goal math (CTO):** 51 payers for Rp 2M (28 for ~Rp 1.1M costs) at a 50/50 Stars/web mix.
  - That needs ~1,000-2,400 free watchlist users at 2.1-5% conversion.
  - 200 stays the paid-launch trigger, not the goal.
  - Distribution is the binding risk.
- **Gates before the build:** E1 tier-A precision LB >= 0.95; E2 listing lag p90 <= 30 min.

## 2026-11-30: ADR-037 accepted in the owner's revised form
- **Scope added:**
  - event badges (deterministic);
  - tier F (opinion/SEO pieces go to the digest only);
  - quiet hours and a daily cap;
  - the digest teaser;
  - a web membership with `/connect`;
  - a 06:30-20:00 window.
- **Success criteria changed:**
  - free-to-paid conversion target 5% -> **2%** (the owner's 0.5-2% band; research median 2.1%);
  - the free watchlist users needed for 51 payers is ~2,500-10,000.
- **New leading indicators:**
  - median 1-5 alerts/user/day;
  - 403 block rate;
  - 24 h activation (>= 3 tickers);
  - digest CTR and teaser CTR (phase 2).
- **Gates:** E1 now also needs recall >= 0.75 and badge precision LB >= 0.95.

## 2026-11-30 (later): ADR-037 revision 2 (verdicts V1-V7)
- **Scope change:** `[INSIDER]` badge out of v1 (cannot be measured to the bar).
- **Analyst pieces never reach instant alerts:** Tier F wins. The same event still alerts through any factual item in its story.
- **Market-recap articles (top gainer/loser) never alert.** Suspension/UMA lists still do.
- **Pricing anchors refreshed:**
  - Invezgo Telegram alerts from Rp 79.9k;
  - KabarBursa Investor Pro Rp 57k/month (insight articles, kabarbursa.com/langganan, search 2026-11-30).
  - Both support the Rp 49-99k band.

## 2026-11-30: owner confirmed V2, noted V5 and E2
- **V2 confirmed (owner):** a governance headline that contains both an opinion word and a corporate-action word is unlikely, so Tier F wins over badges. A story alerts through any factual member.
- **V5 and E2:** noted by the owner, no change.

### User stories these rules serve (P0)
- **V2:** As a paying watchlist user, I want an instant alert only when something happened to my company (a dividend, results, a rights issue, a suspension), not when an analyst publishes an opinion or a price target, so that alerts stay worth reading and the product stays on the information side of OJK's advice line.
  - **Acceptance:** an analyst piece (Tier F) reaches the 17:30 digest, never an instant alert, even when it carries a badge.
  - **Acceptance:** the same event still alerts through another outlet's factual article in the story.
- **V5:** As a user, I want to trust an event badge such as `[SUSPENSI/UMA]` or `[M&A]` enough to act on it, so that a mislabelled alert never misleads me about a listed company (Pasal 93).
  - **Acceptance:** a badge ships only at precision Wilson LB >= 0.95 on 150 positives (<= 2 errors); otherwise it is dropped, never loosened.
  - `[INSIDER]` is out of v1.
- **E2:** As a paying user, I want news on my stocks within an hour of publication, so that I hear it before the market has reacted.
  - **Acceptance (pre-build gate):** for the portals holding >= 80% of company headlines, p90 sitemap listing lag <= 30 min, measured 2026-11-30 and 2026-12-01.
  - A portal that fails gets a 2-hour promise or digest-only, or a faster index.

## 2026-11-30 (later): revision 3 decisions
- **E4 (owner):** fewer duplicate alerts preferred. Merge precision >= 0.90 + recall >= 0.70. Accepted cost: an occasional new event shown only as an edited alert (silent).
- **`[SUSPENSI/UMA]` (owner):** covers suspension, lifting and UMA. It ships only if >= 73 tier-A positives exist to measure; otherwise suspension news still alerts as plain tier A.
- **Market note:** BandarAlert charges Rp 199k / 3 months + PPN 11% (~Rp 73.6k/mo incl. VAT); Invezgo alerts from Rp 79.9k. Our Rp 49-99k band sits inside the market.

## 2026-12-04: pre-build gate tickets filed (owner asked: E2 write-up + E1 tickets)
- **SYS-276 #584, E2 verdict ($0):** reads the 11-30/12-01 freshness reports, joins undated links (EMITENNEWS, INVESTORID) to `sitemaps.published_at`, and computes each source's tier-A share of all sources (Nov). PASS iff the passing sources' shares sum to >= 0.80. On FAIL, the owner picks 2-hour promise / digest-only / faster index per failing source.
  - Preliminary: all-window p90 <= 15.3 min for KOMPAS, CNBC, KONTAN, IDXCHANNEL, BERITASATU. WARTAEKONOMI 1,171/1,184 min. EMITENNEWS/INVESTORID undated.
  - **Risk: WARTAEKONOMI was in the 80% set on 11-16..27**, so E2 may fail on share.
- **SYS-277 #585, E1 (research, dev window 2026-11-01..11-30, <= $1):** frozen tagger in `scripts/experiments/ticker_tagger_e1.py`; a new calibrated `ticker` panel task; precision on 150 tier-A pairs (LB >= 0.95); recall on 200 alias/code pairs (>= 0.75). The build ticket re-checks on a held-out window.
- **SYS-278 #586, E1b (<= $1.50):** per-badge `KEEP`/`DROP` at LB >= 0.95 on min(150, supply); SUSPENSI/UMA is dropped below 73. It needs SYS-277 AC1 (the tier-A tagger).
- **Order:** SYS-276 (no spend, may change the source list) -> SYS-277 -> SYS-278. **Not released**: the QA queue is at the cap (6); the owner releases.
- **2026-12-04 (evening, owner):** SYS-276 #584 released (`ready-for-dev`) together with OPS-64 #583; SYS-277/278 wait on its verdict.

## 2026-12-04 (night): owner decision on E2 (SYS-276 AC5): the architect's recommendation is adopted
Evidence: EXPERIMENTS 2026-12-04 "E2 follow-up"; `.10x/decisions/architect/ticker-news.md` (amendment 2026-12-04). Recorded on #584.

| Source (tier-A share) | Decision | Paid promise |
|---|---|---|
| INVESTORID (16.66%) | Keep the news sitemap. It is undated, not slow (page-time p90 8.0/9.4 min). | Instant, within the hour |
| EMITENNEWS (4.08%) | Keep the news sitemap. It is undated, not slow (p90 6.7/15.4 min). | Instant, within the hour |
| WARTAEKONOMI (6.68%) | Faster index: its homepage. | **Digest-only until SRC-79 #587 passes** |

- **No 2-hour promise:** one paid promise for every alerting source.
- **E2 stays FAIL (53.50%) as measured.** It reaches 80.91% only when SRC-79 passes. That is exactly the 8 fast-lane sources, with 0.91 points of slack.
  - **Risk:** December's shares may drift under 80% even with all 8 passing. Re-measure the shares on the SRC-79 verdict, not at launch.
- **User story (E2b):** as a paying user who watches a stock WARTAEKONOMI covers, I get its news within the hour once the homepage index is proven, and in the 17:30 digest until then, so the instant promise is never broken silently.
- **Filed:** SRC-79 #587 (E2b): a $0, 2-trading-day homepage poll.
  - Bar: p90 <= 30 min on both days **and** coverage >= 0.95 of WARTAEKONOMI's kept articles published 06:30-19:30 WIB.
  - Not released: the QA queue is at 7 (cap 6), so the owner releases it.
- **T3 requirement (recorded here; filed with T3):** for sitemap-undated sources, take `published_at` from the article page (INVESTORID JSON-LD `datePublished`; EMITENNEWS `time-posted`, falling back to `first_seen_at` when the page time is later than first sight).
- **Next in order:** SYS-276 QA PASS (AC5 recorded) -> SYS-277 (E1) -> SYS-278 (E1b). SRC-79 runs in parallel because it is clock-bound, not dev-bound. The owner releases each.

## 2026-12-04 (late): owner released SYS-277 and SRC-79
- **Released** (`status: ready-for-dev`, ledgers `tickets/SYS-277.md`, `tickets/SRC-79.md`): SYS-277 #585 (E1, <= $1) and SRC-79 #587 (E2b, $0). QA queue 3 (SYS-135, SYS-259, SYS-263), under the cap of 6.
- **SRC-79:** AC1/AC2 first; the 2-trading-day poll starts Mon 2026-12-07 at the earliest (12-07 and 12-08); AC4 after the 12-08 19:00 WIB crawl.
- **SYS-277:** check the SumoPod balance covers $1.00 first; no panel run across the 21:00 WIB nightly (SYS-259 AC4).
- **Not released:** SYS-278 #586, until SYS-277 AC1 lands.

## 2026-12-05 (PM): method search filed; T2's held-out AC amended
- **Filed (not released): SYS-286 #597.** The E1 method search on frozen dev draws:
  - arm A, two-sided rules;
  - arm B, preferred: rules + a verifier from outside the panel's families, fail-closed to the digest.
  - Winner rule: A if LB >= 0.965 (<= 1 failure of 150) and recall >= 0.78, else B on the same bar, else NONE (owner).
  - Dev spend <= $2.50; $0.50 of the owner's $3 cap is kept for T2's held-out run. Guide sha256 `dc825c39...` frozen.
  - It is the dev's next ticket once released: the P1 revenue path.
- **T2 (`ticker_tagger` build, not filed) carries this held-out AC when it is filed:**
  - `AC [live]`: given the SYS-286 winner frozen, a fresh held-out window after 2026-11-30 and a frozen draw (stored keys and max `sitemap_id`);
  - when 300 tier-A pairs and the recall draw are graded by the strict-AND panel;
  - then Wilson LB >= 0.95 and recall >= 0.75 (the bar stated as an LB, never as a failure count);
  - spend <= $0.50.
  - T2 is filed after SYS-286 names a winner; with B, T3's poller calls the verifier and `evidence` records `verifier:<model>:<label>`.
- **SYS-278 #586** stays held until the winner: its positives must be tier A under the winning rules.
- **Released (owner, 2026-12-05):** SYS-286 #597 `status: ready-for-dev`, ledger `tickets/SYS-286.md`. It takes the QA queue's last slot (5 of 6).

## 2026-12-05 (later) PM: SYS-286 AC5 -> SYS-287 filed (not released)
- **Owner decision (AC5):** one bounded tightening round B' (architect amendment 2026-12-05 later). Filed as **SYS-287 #598**: list-headline demotion in Arm B; a fresh Nov 150 draw disjoint from SYS-286's; dev bar unchanged; `FROZEN FOR T2: B|B'` written to `data/ticker_eval/e1_t2_frozen.json`; spend <= $0.25 (expected ~$0.04, verifier cached).
- **Success:** a frozen T2 arm, whatever the result. B' is frozen only if its LB beats B's 0.9510 and its recall is >= 0.78. No second round.
- **Budget:** $0.24 spent + <= $0.25 (SYS-287) + $0.50 (T2) is within the owner's $3.
- **Order:** SYS-287 -> T2 (filed after SYS-287 freezes an arm, carrying the held-out AC above) -> SYS-278 #586.
- **Risk:** B' fitted to the failure class on the same month. The fresh disjoint draw limits that; T2's held-out window is the real test.

## 2026-12-06 (owner): SYS-278 released
- **Hold lifted:** SYS-287 #598 passed QA (`fc3c247`, `FROZEN FOR T2: B'` in `data/ticker_eval/e1_t2_frozen.json`, `qwen3.8-flash` verifier + list-headline demotion).
- **Released (owner, 2026-12-06):** **SYS-278 #586** (`status: ready-for-dev`, ledger `tickets/SYS-278.md`). Tier-A positives for E1b must use the frozen Arm B' rules/tagger; spend <= $1.50 (`eval:` usage only); over-cap owner release while 5 of 6 QA tickets are HELD (`OPS-66` #601 moves HELD tickets off dev's cap once implemented).

## 2026-12-07 (PM): T2 filed and released (SYS-291 #603)
- **Filed and released (owner, 2026-12-07):** **SYS-291 #603** (`status: ready-for-dev`, ledger `tickets/SYS-291.md`), Dev #1 (with ADR-040 P1-a `OPS-67 #604` beside it).
- **Inputs:** frozen Arm B' (`data/ticker_eval/e1_t2_frozen.json`, `qwen3.8-flash` verifier, list-headline demotion) from `SYS-287 #598`, and v1 badges (`KEEP ['SUSPENSI/UMA']`, `[Paywall]`) from `SYS-278 #586`.
- **Held-out confirm:** `n = 300` fresh post-`2026-11-30` tier-A pairs + recall draw graded by the strict-AND panel (`LB >= 0.95`, `recall >= 0.75`, spend `<= $0.50` `eval:` usage), frozen in `data/ticker_eval/t2_heldout_20261207.json`.

## 2026-12-07 (later, PM): SYS-291 (T2) QA PASS; E4 (SYS-295) and E5 (SYS-296) filed
- **T2 QA PASS/closed (`7b68445`):** Dec held-out `5/300`, Wilson LB `0.9662` (`>= 0.95`), recall `0.8521` (`>= 0.75`), spend `$0.1652`.
- **Filed (unreleased, ready for owner release alongside ADR-040):**
  - **SYS-295 #608** (E4): story-grouping merge precision (LB `>= 0.90`) and duplicate-collapse recall (`>= 0.70`) sweep on frozen Nov dev draw (`<= $0.50`, gates T4);
  - **SYS-296 #609** (E5): trading-day coverage of outlet top-gainer recap headlines by `17:30 WIB` (`$0` SQL, gates T6 recap line fixed vs optional).
- **T3 (fast-lane poller):** continues to wait on `SRC-79 #587` (WARTAEKONOMI 2-day poll 12-07 & 12-08; `--verdict` after the `12-09 19:00 WIB` crawl).

## 2026-12-07 (night, PM): E4 FAIL / E5 FIXED; SYS-297 (E4 method search) filed and released
- **SYS-295 #608 (E4) QA PASS/closed (`1650455`):** `E4 VERDICT: FAIL` (`EXPERIMENTS.md` "2026-12-07 — SYS-295 (#608)"): best recall `0.288` (`tau=0.30`, LB `0.707`), best LB `0.788` (`tau=0.55`, recall `0.085`); `43/48` wrong merges were `ANTM` daily gold/silver price series. T4 waits on a passing grouping rule.
- **SYS-296 #609 (E5) QA PASS/closed (`e1c4a3f`):** `E5 RECOMMENDATION: FIXED` (`16/16 = 1.000` measurable days by `17:30 WIB`, p50 `16:08` / p90 `17:11` WIB; 9 earlier undated days unmeasurable). T6's daily post keeps the recap line as a fixed element with a fallback.
- **Filed & released (owner, 2026-12-07):** **SYS-297 #610** (E4 method search: out-of-family `qwen3.8-flash` same-story judge fail-closed to split + recurring-series exclusion on frozen Nov draw `data/ticker_eval/e4_dev_20261207.json`, `<= $0.25` `eval:`, `status: ready-for-dev`, ledger `tickets/SYS-297.md`), running in parallel beside `SYS-293 #606`.

## 2026-12-08 (PM): SYS-297 E4 search FAIL (LB 0.8825, recall 0.9909); SYS-299 (E4 B') filed and released
- **SYS-297 #610 QA PASS/closed (`7dcf7b0`):** `E4 SEARCH VERDICT: FAIL` (`EXPERIMENTS.md` "2026-12-07 — SYS-297 (#610)"): Arm B (`qwen3.8-flash` + recurring-series + MinHash) hit `0.9909` recall (`~$0.14/mo`) and `0.8825` precision LB (missing `0.90` by `0.0175`; `9/14` panel splits, `5/14` multi-topic/consequence pairs), spend `$0.0303`.
- **Filed & released (owner, 2026-12-08):** **SYS-299 #613** (E4 B': strict-merge prompt on multi-topic/cause-and-effect/doubt + `confidence == "high"` gate on Arm B, scored on fresh disjoint Nov draw `data/ticker_eval/e4_dev_b_prime_20261208.json`, `<= $0.25` `eval:`, `status: ready-for-dev`, ledger `tickets/SYS-299.md`), running in parallel beside `SYS-298 #612`.

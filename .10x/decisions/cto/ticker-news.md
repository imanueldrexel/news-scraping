# ticker-news — CTO decision (2026-11-29)

**Status:** accepted 2026-11-30. The owner revised ADR-037 (badges, tier F, a 06:30-20:00 window, web membership + `/connect`, a recall bar, a conservative 0.5-2% conversion), plus A1 (Python 3.9, DBT-87 #548) and A2 (no crawl reuse).
Design: `../architect/ticker-news.md` (ADR-037). Product: `../product-manager/ticker-news.md`.
Research: `reports/Ticker news feasibility Indonesia.md` (5 research threads + synthesis, 2026-11-29). Measurements: EXPERIMENTS.md 2026-11-29.

## Verdict
**Feasible, as a price-free, news-only product.** Not feasible as first specified, which was a public daily price-movers post on the Yahoo price lake.

| Part | Verdict | Why (evidence) |
|---|---|---|
| Watchlist alerts (news only) | **Feasible** | Needs no price data. Facts-only text is clear of OJK advice rules (POJK 13/2025 Art. 109; licence only for analysis or recommendations). Copyright Art. 43(c) covers headline + outlet + link within 3x24 h. 68-103 alertable articles/day on 42-66 tickers; 80% from 5 portals. |
| < 1 h alerts | **Feasible with a new fast lane; latency floor unmeasured (E2)** | Today it is ~20 h end to end (fetch median 7.5 h + extraction 13 h). A model-free poller over 8 sources costs ~2 min per 5-min cycle. |
| Daily "why it moved" with prices | **Not feasible now** | IDX "Display" licence ~Rp 2.3M/mo + 300% deposit + index add-on + redistributor fee, likely needs a PT. yfinance is personal use only. And it would mostly say "no news" anyway: only 15.5% of top movers (>= Rp 1 bn value) have a headline-anchored article the same day, 49% none (M7). |
| Daily post without prices (coverage spike + linked outlet recaps) | **Feasible** | Our own data. The outlets' top-gainer recaps exist most trading days (M8). |
| Paid tier, individual, no PT | **Feasible** | Stars (~65% net) and Mayar/Midtrans (~95% net). Tax 0% below Rp 500 jt/yr turnover (PP 20/2026). PSE registration needs an NIB, which an individual can get. |
| Revenue goal (cover costs) | **Feasible, but distribution-bound, not tech-bound** | See "Goal math". |

## Decisions
- **D1 (owner, 2026-11-29): price-free v1.**
  - No ticker-news code path reads the price lake.
  - Movers appear only as the outlets' own recap articles, linked.
  - **Review:** license IDX EOD when MRR > ~Rp 4M (licence + deposit amortised + redistributor fee < 60% of MRR). That needs a PT Perorangan: an owner step with its own decision.
- **D2 (owner, 2026-11-29): both payment paths.**
  - Stars in the bot (the only `/pro` path inside Telegram), plus web checkout (Mayar; Midtrans fallback).
  - **Trade-off accepted:** Telegram ToS 6.2 risk on the web path. Mitigation: the bot never shows web prices or links, and the `WEB_CHECKOUT` kill switch.
- **D3 (CTO): build in-stack.**
  - No vendor sells Indonesian 30-portal ticker news by API at this price.
  - Stockbit and Ajaib show per-ticker news only inside their apps. Invezgo sells Telegram alerts on price/technicals, not news.
  - Build cost is weeks, run cost ~$0.
- **D4 (CTO): a deterministic tagger, not the LLM links.**
  - Only 54.4% of LLM ticker pairs have a code anchor, with clear false links (NATO alliance, toll traffic on JSMR).
  - Alerts use evidence tiers (ADR-037 §3.1) behind gate G-T1 (precision LB >= 0.95, judge panel, ADR-035).
- **D5 (CTO): a separate fast lane that never writes the corpus.**
  - No run-lock, FAISS or dedup-key interaction with the scheduled crawl.
  - It can move to a small VPS (~1 GB RAM) without the 2.2 GB e5 model or 3.7 GB of FAISS vectors.
- **D6 (CTO): hosting split** (refines the PM's "VPS at the first payer").
  - Phase 1 on the PC.
  - Phase 2 moves only the fast lane + bot + webhook + public `/saham` pages to a 2-4 GB VPS, ~Rp 200-450k/mo.
  - The 16 GB move (Rp 1.35-1.75M/mo) is rejected: it would cost more than the goal.
  - Gate E3 first: a datacenter IP may be blocked by portals.
- **D7 (CTO, changes PM scope; owner may veto): no LLM summary in alerts or posts in v1.**
  - The research's main Pasal 93 exposure is a wrong summary of a material fact.
  - Headline + outlet + time + link is enough, and safe.
  - Summaries come back only with a faithfulness check (the NLI work exists, ADR-024).
- **D8 (CTO): compliance minimum before the first public post** (cheap, a checklist in T7):
  - a privacy notice + consent + `/hapusdata` (PP 33/2026 in force 16 Jan 2027);
  - "Info, bukan rekomendasi" on every message;
  - "berita terkait" wording, never "naik karena";
  - "tidak ada berita di N portal yang kami pantau" wording for "no news found";
  - a written personal-trading rule for the owner (the BVN case: Rp 5.35 bn fine for trading tickers one posts about);
  - visible attribution, and a publisher opt-out address (Perpres 32/2024 posture);
  - NIB + PSE registration before charging.

## Goal math (why distribution, not code, decides this)
- **Product run cost:**
  - phase 1 Rp 0;
  - phase 2 ~Rp 0.45M/mo (4 GB VPS ~$24, domain);
  - LLM $0.
- **Whole-project LLM:** ~$36/mo ≈ Rp 0.65M. "Cover costs" ≈ Rp 1.1M/mo; the PM target is MRR >= Rp 2M.
- **Net per payer at Rp 49k:** Stars ~Rp 32k, Mayar QRIS ~Rp 46.7k; a 50/50 mix ~Rp 39k. So Rp 1.1M ≈ **28 payers** and Rp 2M ≈ **51 payers**.
- **Conversion:**
  - At the global freemium median of 2.1% (RevenueCat 2025/26) to 5%, 51 payers needs **1,000-2,400 free watchlist users**.
  - The PM's paid trigger (200 users) is right as the moment to switch payments on, but yields only 4-10 payers.
  - **The binding risk is reach:** the 1,000-subscriber channel target must convert to watchlist users at a high rate, or the channel must grow well past 1,000.
  - The biggest comparable free channel found has 52k subscribers (Belajar Saham+, Sep 2026). Market: 10.36M stock accounts, ~0.9-1.4M monthly active.

## Risks (blast radius, early signal)
1. **Tier-A precision fails G-T1.**
   - Blast radius: nothing has shipped.
   - Response: a method search (owner 11-23), not a lower bar.
2. **Listing lag too slow (E2).**
   - Then the paid promise becomes "within 2 h" or the product stays digest-only.
   - Decided on data before T3.
3. **Telegram 6.2 enforcement** on the web checkout.
   - Kill switch.
   - Stars stays.
4. **Portal blocking from a datacenter IP** (E3).
   - Keep the fast lane on the PC, or keep those sources there.
5. **Brokers copy it** (Stockbit/Ajaib can add watchlist news pushes cheaply).
   - Our edges: broker-neutral, 30 portals merged per story, "no news" counts, Telegram-native.
   - Review if a broker ships push news alerts.
6. **Legal readings come from secondary sources** (the report's caveat).
   - Before the paid launch, a one-hour paid consult with an Indonesian capital-markets lawyer on the OJK line and Perpres 32/2024: ~Rp 1-3M. That is an owner decision, not a gate on the free phase.
7. **Alert noise** (a story mis-merge hides news; list articles spam).
   - Tier L never alerts.
   - E4 gates the merge rule.

## Reversibility
- **Two-way doors:**
  - the tagger rules (re-gated on change);
  - fast-lane sources and cadence;
  - hosting (PC or VPS);
  - the web checkout (flag).
- **Sticky:**
  - the public channel's name/brand;
  - Stars subscriptions (they live in Telegram; migrating payers means a new invoice);
  - the PSE/NIB registration (cheap, but it is a legal identity).

## Review points
1. After E1+E2: go/no-go on the build lane. Either failing triggers a method search.
2. Four weeks after the free channel launches: subscribers vs 1,000, and watchlist users vs 200.
3. Three months after the paid launch: payers vs 28 (costs) and 51 (Rp 2M).
4. When MRR > Rp 4M: the IDX EOD licence (D1 review) and a PT Perorangan.

## Effort (solo developer with Claude, after the timeline lane, owner's order)
- Research lane T1: ~2-3 days, ~$0.15.
- Phase 1, T2-T6: ~2-3 weeks.
- Phase 2, T7-T10: ~2 weeks plus the owner's NIB/Mayar/Stars setup.

## 2026-11-30 update (owner's ADR revision)
- **Goal math with the owner's 0.5-2.0% conversion band:** 51 payers needs **~2,500-10,000 free watchlist users**; 28 payers (costs only) needs ~1,400-5,600. Distribution stays the binding risk, and it is larger than first estimated.
- **The E2 gate is kept as a pre-build gate (R2).** E2 runs 2026-11-30 and 2026-12-01 (Task Scheduler, read-only, $0).
- **Badge precision joins E1 (R3):** a wrong `[M&A]` or `[SUSPENSI/UMA]` badge is a misleading statement.
- **Competitor names in the revision are unverified (R1).**

## 2026-11-30 (later): owner's ADR-037 revision 2 checked before acceptance (owner: "don't believe 100%, research first")
- **Accepted:**
  - the owner's Tier L multi-company refinement (+ a recap rule);
  - RSS where verified;
  - E2/E1 table structure;
  - live p95 < 60 min;
  - A2 restated;
  - the 2% target;
  - the competitor context, corrected.
- **Declined:** badge-over-F precedence. The motivating case is absent from 3 months of headlines, and the rule would promote 22 analyst projections to instant alerts.
- **Corrected:**
  - "75 positives avoids small-n failures": 75 allows 0 errors, so n = 150; INSIDER is dropped.
  - E3 "acceptable rate" is now an observable bar.
  - R1 "verified" is now "partly verified".
- **Evidence:** EXPERIMENTS.md 2026-11-30 "ADR-037 revision 2 check"; ADR-037 V1-V7.

## 2026-11-30 (later): owner's revision 3 compared with the accepted ADR-037 (CTO + architect)
- **Accepted:**
  - the competitor facts, now verified on the vendors' docs (V11). They show the `/connect` linking pattern; BandarAlert also sells by QRIS inside its bot. That is market practice, not ToS clearance.
  - the alert state machine, restated per user (V10);
  - the edit guardrail (V12);
  - SUSPENSI/UMA covering all status changes, with supply measured first (V9).
- **Owner decision against the CTO recommendation (V8):** E4 merge precision LB >= 0.90 (CTO proposed 0.95) + recall >= 0.70.
  - Accepted risk: a false merge is a silent edit, ~2-5 hidden events/day at the bar.
  - Review if users report missed events after launch.

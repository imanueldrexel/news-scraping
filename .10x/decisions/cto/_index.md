
- [sys-63-sys-67-decisions](sys-63-sys-67-decisions.md) — SYS-67 accepted as scoped; SYS-63 stored-row repair approved after SYS-72 (SYS-73)
- [night-2026-10-04-p1-p2](night-2026-10-04-p1-p2.md) — no bot-protection circumvention; extraction live on DeepSeek, 4 workers, nightly 21:00 (ADR-004)
- [newsletter-5min-edition](newsletter-5min-edition.md) — 2026-10-05: general briefing finance-first (no quota); judul ask 10 accept 12; top-6 stories guaranteed; word-overlap duplicate guard; first-try target retired, cost cap $0.05/day
- [llm-budget](llm-budget.md) — 2026-10-12: project LLM budget ~$100 (SumoPod prepaid); extract every article; cap 8 until the backlog clears, 1.5 from 2026-10-15; monetization deferred
- [qa-senior-fixes-2026-10-12](qa-senior-fixes-2026-10-12.md) — 2026-10-12 QA + senior list: SYS-111/139/104/140/141/137/138/112/142, DBT-65/66/67; owner decisions; ADR-010/011/012

- [nli-faithfulness](nli-faithfulness.md) -- build in shadow, 2026-10-25
- [entity-links](entity-links.md) -- 2026-11-16: the bet, go/no-go G1/G2, link cost ~$7 + ~$3/mo under the narrow queue, risks
- [newsletter-story-arcs](newsletter-story-arcs.md) -- 2026-11-16: story memory stays the arcs go-live gate; SYS-151 AC4 failed on the Gibran replay; AC2 changed to per sentence
- 2026-11-18 entity-links: price source = Springboard parquet lake (DuckDB reader); G1 critical path SYS-120+119 -> 121 -> 212 -> 213; SYS-120 released, SYS-118 held
- 2026-11-18 (night) entity-links: non-IDX tickers are cleared (SYS-215), not merged; SYS-215 off the G1 path; held items and their owner steps listed
- 2026-11-21 (evening) entity-links: G2 FAIL (0.567, two raters, kappa 0.89); recommend stop at clean KB + Terkait, no SYS-124; one prompt revision cannot reach the gates (ceiling 0.75); owner aligned 2026-11-21
- [entity-pages](entity-pages.md) -- 2026-11-21: build C after canonicalisation; deterministic merge rules + SYS-117 undo widened to all types; mononyms per article; resolve-on-write; nightly co-mention table; $0 LLM for pages; owner aligned 2026-11-21 late (batch 1 top 500; Wikidata QID as merge key only)
- [quality-judging](quality-judging.md) -- 2026-11-23: no owner hand checks (owner aligned): factual bars are scripts, semantic bars go to the OPS-53 #509 two-family judge panel calibrated on the owner's existing labels, pass at the Wilson bound; research before any build (ADR-035)
- 2026-11-23 (night): quality-judging D1/D5/D3 proposed (all lines + 5 printed; kappa >= 0.60 and 3/4 recall on >= 10 failing anchors; prune pre-approved behind 6 gates); D2 decided: glm-5.3-flash (OPS-54 #512).
- [entity-timeline](entity-timeline.md) -- 2026-11-24: build in-stack (no vendor fits); owner: one moment per occurrence, TIMELINE cap $0.50/day + $10 history; research R0-R5 (~$3-5) before build, build after SYS-133; ADR-036 proposed
- 2026-11-29 (night): entity-timeline: stop merge-rule iteration; core moment = one actor's one act on one stated date, via per-article event frames (code cannot-links); linked reaction/follow-up rows; E1/E2 capped at $1 each (entity-timeline.md).
- [ticker-news](ticker-news.md) -- 2026-11-29: feasibility verdict (5 research threads + 4 measurements). Owner: D1 price-free v1 (IDX Display licence ~Rp 2.3M/mo + PT; Yahoo lake personal-use), D2 Stars + web checkout. CTO: deterministic tagger (LLM links are mentions, 54% anchored), a model-free fast lane that never writes the corpus, phase-2 small VPS (not 16 GB), no LLM text in v1; goal is distribution-bound (51 payers ~ 1-2.4k free users); gates E1/E2; ADR-037 proposed
- 2026-11-30 ticker-news: ADR-037 ACCEPTED in the owner's revised form + A1 (Python 3.9; DBT-87 #548) + A2 (no crawl reuse); conversion band 0.5-2% -> 2.5-10k free users for 51 payers; E2 scheduled 11-30/12-01

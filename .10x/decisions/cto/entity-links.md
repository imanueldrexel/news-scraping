# Entity links: strategy (CTO, 2026-11-16)

Tracker #315 · ADR-009 (Accepted 2026-11-16) · PM `../product-manager/entity-links.md`.

## The bet
News about one company reaches the prices of linked companies late (Cohen & Frazzini for customers and suppliers; Scherbina & Schlusche for co-mentioned firms). IDX is less covered than the markets those papers studied, which argues for a larger lag, and has auto-rejection limits, suspensions and thin names, which argue against being able to use it. Nobody knows which wins here. The programme is built to find out at the lowest cost and to leave something useful if the answer is no.

## What is worth having even with no edge
- One entity per listed company, with aliases. `kb_query`, the arcs' second membership signal (ADR-016 §6) and Tanya Berita all want this.
- KSEI ownership and company groups as data.
- The "Terkait" line in the newsletter.

Those are M1 and M2. The signal engine, the detectors and the gate (M1's tail, M3, M4) are the bet itself.

## Go / no-go points
| Point | Evidence | Decision |
|---|---|---|
| **G1**, end of M1 | `group_divergence` backtest on price history with today's groups (hindsight labelled) | Owner: build M3/M4, or stop the signal work and keep M1 + M2's links and Terkait |
| **G2**, M2 pilot | Hand-checked link precision | Below 85% after two prompt revisions: no paid pass; `second_order` is dropped and M2 ships ownership links only |
| **M4** | Forward-test report | Owner lists the detectors that passed, possibly none |

A stop at G1 costs about a third of the programme and keeps everything in "worth having".

## Build, buy, reuse
| Need | Choice | Why |
|---|---|---|
| Ownership | KSEI's monthly file | Official, structured, free |
| Listed-company list | IDX's published list, committed as CSV, monthly manual refresh | 950 rows; scraping IDX is not worth a crawler |
| Prices | The owner's existing database, read-only | Already maintained; no second copy |
| Typed links | Own job on the existing `ExtractionProvider` (DeepSeek through SumoPod) | Same provider, guards and usage accounting as extraction (ADR-003) |
| Graph storage | Postgres | ADR-009 §1 |
| Statistics | NumPy bootstrap, written here | Small, testable on synthetic data; no new dependency |

## Money
| Item | As specified (kept, owner's D1) | Narrow queue (declined) |
|---|---|---|
| One-time link pass | ~$66 (190,342 articles × $0.00035) | ~$7 (20,669 articles) |
| Ongoing links | ~$18 a month | ~$3 a month |
| Pilot | < $0.20 | same |
| Everything else | $0 (no model calls in merge, KSEI, prices, signals, pages) | same |

Budget rules (extending `llm-budget.md`):
- `LINKS_DAILY_COST_LIMIT_USD` defaults to 1.50. New articles alone cost about $0.62 a day (1,764 × $0.00035), so the backlog clears at about $0.88 a day, in roughly 2.5 months.
- Links never run before the night's extraction has finished or stopped; extraction keeps priority on the shared balance.
- The SYS-124 approval request carries the recount after the merge. If it exceeds $80 the owner is asked again rather than the cap raised. The shared SumoPod balance then carries about $36 (extraction) + $18 (links) a month, plus the pass.

## Risks
| Risk | Likelihood | Answer |
|---|---|---|
| No edge | Real | G1 early; forward test honest about n; M1/M2 keep their value |
| Price DB lacks adjustment, volume or status | Unknown until SYS-120 | Unadjusted prices block the engine (an adjustment ticket first); a missing flag is shown as unavailable, never guessed |
| A wrong merge poisons every later link | Reduced | Alias rule instead of ticker rule; dry run; exact undo; pg_dump |
| Plausible wrong news links | Real | Evidence sentence shown everywhere; per-type precision floor; well-backed needs two distinct sentences |
| The host sleeps or the SumoPod balance runs out (both happened in October and November) | Recurring | Jobs are queue-driven and resume; a missed signal day is recorded in `crawl_log`, and the outcome job fills by trading day, not by run |
| Memory: the nightly chain adds jobs to a host that already runs the crawl, extraction and the newsletter | Medium | The link and signal jobs must not build the crawler's composition root (no e5-large, no FAISS); same lesson as DBT-74 |
| Reading too much into a small n | Real | The gate is a script and a written rule; passing is the owner's recorded decision, never automatic |

## Principles for this programme
1. Exact rules over similarity wherever a wrong match would persist.
2. Every production write: dry run, pg_dump, the owner's approval, an undo that has been tested.
3. Nothing reader-facing shows a number the code cannot trace to a stored row (evidence sentence, KSEI row, price snapshot).
4. Measure before scaling: pilot before the pass, backtest before the forward test, recount before the approval.

## 2026-11-18: price source and order to G1 (owner aligned)
- **Price source is Springboard's parquet lake**, read from disk (SYS-120 facts on #297). Two-way door: one adapter class (`LakePriceSource`) maps the lake's schema; swap it if the source moves. Reader: DuckDB (one wheel, no transitive deps, glob reads over the per-year files). Easily reversible.
- **The lake is not a contract.** Springboard rewrites history (the 2026-10-05 repair removed 30,576 bars, and `adj_c` changes at every ex-date). This is safe because every signal keeps its own price snapshot (spec), and returns on `adj_c` are consistent under back-adjustment.
- **Staleness:** Springboard's 17:30 run does not wake a sleeping host. The signal job (SYS-127) must refuse when the latest IHSG bar is older than the last closed session. Add this as an AC when SYS-127 is rewritten for M3.
- **G1's critical path:** SYS-120 + SYS-119 -> SYS-121 -> SYS-212 -> SYS-213. The merge (SYS-117/118) is not on it. The slow inputs are the owner's: the KSEI file (SYS-121 parses a real one) and the IHSG backfill (springboard#45).
- **Owner (2026-11-18):** released SYS-120. Held SYS-118 (its index needs SYS-117's production merge first) so the dev run, at the 6-ticket ready-for-qa cap with SYS-151 holding one slot, reaches SYS-120 and SYS-121. Dev order: SRC-63, SYS-209, SYS-117, SYS-119, SYS-120, SYS-121.
- **Survivorship:** the lake has only today's listing, so G1 is an upper bound. That is acceptable for a relative test (member vs group), and the report states it.

## 2026-11-18 (night): held items after QA, SYS-215
- **Decision (owner): non-IDX tickers are cleared, not merged.** After SYS-117's production apply, 163 non-IDX tickers (447 organisation rows: AAPL, `*.HK`) are still on more than one entity (SYS-215 #484). No reader uses a foreign ticker and the price lake is IDX-only, so SYS-215 clears the ticker on organisation rows whose ticker is not in `listed_companies`, through `entity_ticker_removals` with an exact undo. Names, mentions and aliases stay. Rejected: a foreign alias anchor (new data source, no consumer); a partial index that scopes by pattern (`[A-Z]{4}` matches AAPL). Revisit when SYS-121 or the signal work first needs a non-IDX ticker.
- **SYS-215 is not on G1's critical path.** It blocks SYS-118's index and the literal reading of SYS-119 AC4 query 1 only. Dev order is unchanged; SYS-215 then SYS-118 follow.
- **Held items, recommended (awaiting the owner's yes):** SRC-63 AC3: approve the NULL write on the 5,223 OKEZONE `published_at` rows after a fresh backup; SYS-120 AC4: owner confirms the six facts on #297; SYS-120 AC3 waits on springboard#45; SYS-119 AC4: read query 2 after the 21:00 run, query 1 only after SYS-215's production clear.

## 2026-11-21 (evening): G2 verdict -- FAIL; decision: stop at "clean knowledge base + Terkait" (owner aligned 2026-11-21)
- **Evidence:** owner's 150 verdicts, overall 0.567 (85/150), supplier_of 0.424 (14/33), lender_to 0.500 (17/34); recall 0.944. Claude's independent read agrees on 142/150 (kappa 0.89, both 85 y), so the number is not one reader's strictness. EXPERIMENTS.md 2026-11-21 G2 entry; #300.
- **Headroom of one prompt revision (the 11-16 rule allowed two):** even if a new prompt fixed every direction reversal (18) and every jv_partner misuse (10), overall is 113/150 = 0.75, supplier_of 0.67 (with investment-as-supply also fixed), lender_to 0.76: all three gates still fail. Passing needs, on top, 15 of the 23 "named together, no stated link" errors gone, which is reading comprehension, not a rule a prompt line fixes. So the 11-16 "two revisions" allowance is superseded by the owner's G1-day rule ("if the pilot fails G2, stop").
- **Recommendation (A): stop.** SYS-124 #301 not built (saves ~$66 + ~$18/month, about two thirds of the ~$100 SumoPod balance). `second_order` and `rising_attention` have no input, so SYS-127 #304, SYS-131 #308 and migration A3 are not built. Kept: one entity per listed company, aliases, sectors, KSEI ownership groups. (Correction: Terkait, SYS-135 #312, is not built; as specified it needs news links after G2. A KSEI-group-only Terkait is possible at $0 in model calls and needs a rewritten SYS-135, which is the owner's call.) The SYS-122 job stays in the code, unscheduled (no task registered; verified 2026-11-21), and the pilot tooling stays, so a re-test costs ~$0.13 + the owner's 1.5 h.
- **Rejected:** (B) one bounded prompt revision + pilot 3: ~1 dev day, ~$0.13, another 1.5 h of the owner's reading, for a ceiling computed above to fail. (C) store only shareholder_of from news (0.93 on n=14): KSEI already gives official ownership for every listed company; the news-only remainder has no consumer. (D) store all links marked "unverified": 43% wrong links with evidence sentences shown to readers breaks principle 3's spirit and the "plausible wrong news links" risk.
- **Review trigger:** a materially stronger extraction model affordable on SumoPod, or a named consumer of supplier/lender links. Then re-run `link_pilot.py run --per-group 80` + `sample` + hand check, unchanged gates. Two-way door.
- **Owner actions if aligned:** record G2 FAIL on #315; close SYS-124 #301, SYS-127 #304, SYS-131 #308 (and SYS-129 #306, still open) as not planned. QA closes SYS-123 (a measured FAIL meets AC4).
- **Owner aligned (2026-11-21):** "I'm aggree." The programme stops at G2. The decision stands until a review trigger above fires.

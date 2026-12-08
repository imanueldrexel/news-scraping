# Entity links: review of the goal, approach and tickets (2026-11-16)

Scope: tracker #315, SYS-113..136 (#290..#313), OPS-48 (#314), spec `.10x/specs/2026-10-11-entity-links-design.md`.
Evidence: EXPERIMENTS.md "2026-11-16 — entity-links review" (read-only SQL on `newsaggregator`).
Status of every recommendation below: **proposed**. Nothing here overrides owner decisions 1–9 of the spec until the owner says yes (list in `.10x/decisions/product-manager/entity-links.md`).

## Verdict
The goal and the main choices hold: KSEI as the ownership backbone, a separate link job with a substring-checked evidence sentence, a read-only price adapter, a forward test before anything is called a signal, exact merge undo. Five things should change before code starts. Two are cost or correctness problems the October numbers hid (R1, R2), one is the order of work (R3), and two make the final gate mean what the owner thinks it means (R4, R5).

## What changed since the spec was written (2026-10-11 → 2026-11-16)
| | Spec / tickets say | Today |
|---|---|---|
| Articles / extracted | 114,524 / 59,723 | 234,743 / 200,904 |
| Entity mentions | 482k | 1,813,136 |
| ORGANIZATION entities | n/a | 109,835, of which 4,007 hold a ticker |
| Distinct tickers (4-letter) | 960 | 1,636 (1,140) against ~950 listed |
| Tickers held by more than one entity | "BBCA ×5, PGAS ×17" | 755 tickers; BBRI ×31, PGAS ×28, ANTM ×24, BBCA ×9 |
| Org mentions on a tickered entity | n/a | 50,221 of 637,161 (8%) |
| Extraction cost, measured | ~$0.00024/article assumed | $11.62 / 33,426 calls = $0.00035/call (last 14 days) |

## Findings and recommendations

### R1. The link-job queue as written costs about $66 once and about $18 a month, not $20 and under $1 a day
- The spec's queue is "extracted articles with ≥ 2 resolved ORGANIZATION/PERSON entities". That is 190,342 articles today and 1,764 a day (14-day mean, in a window where the budget cap stopped extraction on three days, so the real daily figure is higher).
- At the measured $0.00035 a call: about $66 for the backlog and about $18 a month ongoing. The project's whole LLM budget is about $100 and extraction already takes about $36 a month.
- Most of that queue cannot produce a link the goal can use: Polri, DPR, Mahkamah Konstitusi and TNI are among the ten most-mentioned organisations. A link is useful only when a listed company is at one end, or one ownership step away from one, and KSEI covers the ownership step.
- **Recommendation:** queue = extracted articles that name **≥ 1 listed company and ≥ 1 other organisation**. Today: 20,669 articles (markets 7,532, corporate 6,533, the rest 6,604) and 289 a day → about **$7 once, about $3 a month**. Recount after the merge (R2 moves tickers both ways) and put the recount in the SYS-124 approval request.

### R2. "Same valid ticker → merge" would fold wrong companies together, and misses listed companies that hold no ticker
The ticker on an entity is whatever the extraction model wrote. Three kinds of error are in the store now:
- **Wrong company under a real ticker.** PGAS's 28 entities include `Pertamina MOR V/Jatimbalinus`, `Pertamina EP Zona 7`, `Pertamina Patra Niaga Wilayah Kalimantan Barat`, `Pertamina Jagir`. The spec's rule merges them into PGN. The spec's own sibling case (`Bank BCA Syariah` ≠ BBCA) is the same failure and the rule as written does not prevent it.
- **Not a ticker.** `Bank Syariah Indonesia` holds `BSI` (the ticker is BRIS); `PLN`, `PERTAMINA`, `GOOGL`, `JPM` are stored as tickers. The spec handles this (null when not in `listed_companies`).
- **Listed company with no ticker.** `Garuda Indonesia` (GIAA) has 303 mentions and no ticker. Only 8% of organisation mentions sit on a tickered entity, so the 289-a-day queue in R1 is a floor.

**Recommendation** (still exact rules, no fuzzy matching):
1. `listed_companies` gets a companion `listed_company_aliases` (ticker, alias): the legal name, the ticker itself, and curated short names (BRI, BCA, Antam, PGN, Telkom…). Seeded from the current data: for each listed ticker, the entity names in its group with ≥ 5 mentions, reviewed once by the owner in the dry-run report. An alias that maps to two tickers is refused at load.
2. An entity is merged into a listed company only when its normalised name **is** the legal name or an alias (tier 1), or is one of those followed by a branch word from a closed list: `cabang, kcp, kcu, kantor, unit, region, regional, kanwil, wilayah` (tier 2).
3. Any other entity holding that ticker keeps its row and **loses the ticker** (tier 3). It is listed in the dry-run report, where the owner can promote its name to an alias.
4. An untickered organisation whose normalised name is an alias of exactly one listed company gains the ticker and is merged (Garuda Indonesia → GIAA).
5. The dry run prints, per ticker: tier-1/2 rows and mentions, tier-3 rows and mentions, tier-4 gains. The owner approves a 950-row summary plus the tier-3 list, instead of vetoing 755 groups one by one.

### R3. The order puts the answer to "is there an edge?" last, and the forward-test clock starts last too
- As ordered, the first signal is logged after entity cleanup, KSEI, the link job, the pilot, the full pass, the graph and the engine: about 20 tickets in. The gate then needs n ≥ 50 and a 60-trading-day window, so about three more months. A "no edge" answer arrives after everything is built.
- `group_divergence` needs none of the news-link work: only listed companies, KSEI groups and prices. It is also the one detector the spec says can be backtested on price history.
- **Recommendation:** four milestones, each ending in something the owner can read or use (plan in `.10x/decisions/engineering-manager/entity-links.md`):
  - **M1 anchor, ownership, prices:** listed companies + merge, KSEI, PriceSource, groups from ownership only, the `group_divergence` price backtest, then the signal core + outcome filler logging `group_divergence` in shadow. **Gate G1 (owner):** read the backtest; continue, or stop at "clean knowledge base + Terkait line".
  - **M2 news links:** link job, pilot, pass, graph view, `second_order` logging in shadow, newsletter "Terkait", `/entitas`.
  - **M3 attention and the signal page:** weekly co-mentions, `rising_attention`, `/sinyal`, scheduling.
  - **M4 gate:** report, owner's `LINK_DETECTORS_PASSED`, "Efek berantai".
- SYS-114 (publication timestamp) moves to the very front: every crawl day without it is a day of signals aligned on a two-day window.
- **SYS-120 is the critical path of M1 and it is blocked on the owner.** It should be the first thing asked for.

### R4. The gate counts candidates as independent and compares them with the wrong baseline
- **Not independent.** One trigger (say a coal-price day) produces many candidates that move together. Fifty candidates from eight trigger days is not n = 50. Count **trigger events** (trigger entity × trading day): n ≥ 50 events, and the bootstrap resamples events, not candidates.
- **Baseline not matched on the selection.** Candidates are chosen because they had *not reacted* that day. Random same-sector stocks include the ones that already moved. The baseline pool should be same sector, same date, unflagged **and not reacted**.
- **24 tests, corrected for 4.** Three detectors × four windows × two cuts. Name one primary window per detector before any outcome is seen (`second_order` 5 days, `group_divergence` 5 days, `rising_attention` 20 days); the gate decides on that one, the others are reported. The owner's p < 0.0125 and 1.2× stay as they are.
- **Entry price.** A signal computed after the close cannot be bought at that close. If the price DB has opens, `ret_w` starts at the next open; if not, the report says the 1-day number is optimistic. One more fact to ask for on SYS-120.

### R5. The gate tests "will it move", the goal is "is it wrongly priced"
- Mean |return| passing 1.2× shows the candidates are more volatile than the baseline. It does not say which way, and a candidate list without a direction cannot be acted on.
- The spec reports direction-hint accuracy but gates nothing on it.
- **Recommendation:** keep the approved |return| gate for *showing* a detector. Add one rule for *printing a direction*: the hint is shown (web and newsletter) only when its accuracy at the primary window is above 50% with a one-sided binomial p < 0.05 on the same events. Otherwise the candidate is shown with "arah belum teruji". `rising_attention` has no hint and is unaffected.

### R6. Board links from news and the person merge can leave v1
- The October probe found board wording in 22% of company-pair articles, "mostly *direktur utama X said*": an officer of the article's own company, not a link between two companies.
- A board link only connects two companies when the same person is resolved on both. That needs the person merge (88,331 PERSON entities, no surname folding), which is the least reliable merge and is not needed for anything else in this feature.
- **Recommendation:** v1 drops `director_of` / `commissioner_of` from the link types and the shared-director edge from groups, and the merge tool handles organisations only. Groups come from KSEI ≥ 20% stakes plus `subsidiary_of` / `same_group` news links. A probe ticket checks whether IDX's company profiles (directors, commissioners, subsidiaries) can be fetched as structured data; if yes, that is the board source, later.

### R7. "Well-backed" can be met by one wire story printed twice
- Evidence count ≥ 2 or two outlets is the rule. A syndicated Antara story appears on several portals with the same sentence.
- **Recommendation:** count evidence by **distinct normalised evidence sentence**. The same sentence on two portals is one piece of evidence and one source.

### R8. Co-mention needs a weight and a scope before it is built on 1.8M mentions
- Entities per article: median 5, p90 10, p99 18, max 112. A market wrap that lists 30 tickers creates 435 pairs and will fire `rising_attention` by itself. The spec says "weighted co-mention degree" without a weight.
- **Recommendation:** only pairs with ≥ 1 listed company; each article adds 1/(k−1) to a pair, k = organisations in the article; articles with more than 10 listed companies are skipped (counted in the run note).

### R9. Smaller points
- **Link pilot check:** 100 links over 9 types is about 11 a type, too few to see a bad type. Use 150, with ≥ 20 each for supplier, customer and lender (the weight-1.0 types), a floor of 80% on each of those three besides the 85% overall, and a swapped direction counts as wrong.
- **Link state:** "akan mengakuisisi", "batal", "mengakhiri kontrak" are stated links that are not current. Add `state` (`berjalan` / `rencana` / `berakhir`) to the output; only `berjalan` counts toward well-backed.
- **Migration batch A** creates `link_signals` and `entity_comention_weekly` months before their code exists, and their shape will change. Split it: A1 (M1 objects), A2 (link job columns, at M2), A3 (signals, when the core is built). Each is additive and small. This trades the owner's "one approval" for three cheap ones; batches A1 + merge + B can still share one.
- **Stale numbers** in SYS-116, SYS-117, SYS-124, SYS-126 and the tracker (see the table above).

### R10. The tickets predate the bounded contract (OPS-50)
- All 25 use "Done when". CLAUDE.md lets a legacy Done-when stand as the criteria, but several tickets hold more than one behaviour and will not fit 2–5 criteria or three QA rounds:
  - SYS-127 is five behaviours (returns, alignment, triggers, flags, ranking + task).
  - SYS-115 is eight schema objects for four milestones.
  - SYS-125 is the view and the group builder.
- **Recommendation:** rewrite each ticket into the bounded form when its milestone starts, not all at once (later milestones may change at G1). The M1 rewrites are drafted in `.10x/decisions/senior-engineer/entity-links.md`.

## Ticket-by-ticket
| Ticket | Keep / change |
|---|---|
| SYS-113 #290 | Done by this session's documents, once the owner accepts ADR-009 |
| SYS-114 #291 | Keep; move to first; no dependency on the big migration (own one-column migration) |
| SYS-115 #292 | Split into A1 / A2 / A3 (R9) |
| SYS-116 #293 | Add `listed_company_aliases` and the seed from current groups (R2); numbers |
| SYS-117 #294 | Tiered rule, organisations only, tier-3 ticker removal, tier-4 gain (R2, R6); numbers |
| SYS-118 #295 | Keep |
| SYS-119 #296 | Resolution order uses the alias table and the tier rule; a model ticker is never trusted alone (R2) |
| SYS-120 #297 | Keep; add "open price?" to the facts; first owner ask (R3, R4) |
| SYS-121 #298 | Keep |
| SYS-122 #299 | Narrow queue (R1); drop board types (R6); add `state` (R9) |
| SYS-123 #300 | 150 links, per-type floor (R9) |
| SYS-124 #301 | Recount and reprice (R1) |
| SYS-125 #302 | Split: groups from ownership (M1) / view + well-backed with distinct sentences (M2) (R3, R7) |
| SYS-126 #303 | Scope, weight, cap (R8); numbers |
| SYS-127 #304 | Split into core pieces; moves into M1 after the backtest (R3, R10) |
| SYS-128 #305 | Keep; M2 |
| SYS-129 #306 | Backtest first, as its own ticket, before the detector (R3) |
| SYS-130 #307 | Keep; M3 |
| SYS-131 #308 | Keep; M1 (the clock); next-open entry when available (R4) |
| SYS-132 #309 | Event-level n and bootstrap, matched baseline, primary window, direction rule (R4, R5) |
| SYS-133 #310, SYS-134 #311 | Keep; M2 / M3 |
| SYS-135 #312 | Keep; M2 |
| SYS-136 #313 | Keep; direction printed only under R5 |
| OPS-48 #314 | Keep; M3, with a first slice in M1 for the daily signal + outcome job |
| New | Probe: IDX company profiles as a structured board/subsidiary source (R6) |

## What was not checked
- KSEI's file and IDX's company list were not downloaded in this review; their formats are still as described in October.
- The owner's price database has not been seen. Every price-dependent statement is conditional on SYS-120's answers.
- The 289-a-day queue relies on today's model-written tickers. The real number comes after the merge.

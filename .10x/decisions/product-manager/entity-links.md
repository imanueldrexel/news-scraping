# Entity links: product decisions (PM, 2026-11-16)

Tracker #315 · spec `.10x/specs/2026-10-11-entity-links-design.md` · review `.10x/reviews/2026-11-16-entity-links-review.md` · ADR-009 (Accepted 2026-11-16).

## Problem
The knowledge base names who is in the news but not how they are tied to each other. The owner wants to see which **listed companies are exposed to a piece of news that their price has not reflected yet**, and wants the newsletter to say which listed companies a story touches.

## Who uses it
- **The owner, as an investor:** one page a day (`/sinyal`) with at most five candidates to check, each with the path, the evidence sentence and what the price did.
- **The owner, as the newsletter's reader:** a "Terkait" line on a top story; later an "Efek berantai" section, only from detectors that passed.
- Nobody else. No accounts, no alerts, no orders.

## Settled by the owner (2026-10-10/12), unchanged
Decisions 1–9 of the spec: three patterns; prices from the owner's database; web + newsletter; approach B; KSEI backbone; windows 1/5/20/60; every listed stock, flagged; top 5 a day; exact merge undo; pilot before the paid pass; a detector reaches the newsletter only through `LINK_DETECTORS_PASSED`.

## Success measures
| Measure | Target | When it is known |
|---|---|---|
| Entities per listed ticker | exactly 1 | end of M1 |
| Organisation mentions resolved to a listed company | reported before and after the merge (8% of org mentions sit on a tickered entity today) | end of M1 |
| Wrong merges found by the owner in the tier-3 / alias review | 0 applied | M1 dry run |
| `group_divergence` backtest | a report the owner can read: effect at 5 days against the matched baseline, by year | end of M1 (G1) |
| Link precision, hand check | ≥ 85% overall, ≥ 80% on supplier / customer / lender | M2 pilot (G2) |
| Link cost | about $66 one-time and $18 a month (D1), recounted after the merge and approved before the pass | M2 |
| Signals logged per week in shadow | reported; no target | from M1 |
| A detector passes | 1.2× the matched baseline, n ≥ 50 trigger events, p < 0.0125 at its primary window | M4, about 3–4 months after its first logged signal |

## Milestones and gates
| | Delivers | Gate at the end |
|---|---|---|
| **M0** | Documents, ADR-009, the owner's answers below | Owner accepts ADR-009 |
| **M1** anchor, ownership, prices | One entity per ticker; KSEI ownership and groups; price adapter; `group_divergence` backtest; shadow logging of `group_divergence` begins | **G1, owner:** continue to M2–M4, or stop at "clean knowledge base + Terkait" |
| **M2** news links | Link job, pilot, pass; `/entitas`; newsletter "Terkait"; `second_order` logging begins | **G2:** link precision; owner approves the paid pass |
| **M3** attention + signal page | Weekly co-mentions; `rising_attention`; `/sinyal` (eksperimen); scheduled chain | none |
| **M4** gate | Gate report; `LINK_DETECTORS_PASSED`; "Efek berantai" | **Owner** lists passed detectors |

What is live after each: M1 correct entity counts in `kb_query`; M2 `/entitas` and "Terkait"; M3 `/sinyal`; M4 "Efek berantai".

## Decisions the owner was asked for: answered 2026-11-16
| # | Answer | What it means |
|---|---|---|
| D1 | **No** | The link job keeps the spec's queue: every article with two or more organisations or people. "We never know in the future that connection becomes matter." About $66 once, $18 a month |
| D2 | **Yes** | BCA / Bank Central Asia / BBCA.JK / BBCA are one entity (the owner's example) |
| D3 | **Yes** | Owner groups matter; M1 → M4 with G1 |
| D4 | **Yes** | |
| D5 | **Yes** | "Make sure the testing is robust enough so that it doesn't introduce any bias": forward signals only, rules frozen before the first one, each trigger event counted once, the test run once |
| D6 | **Yes** | Owner groups come from KSEI; no board links, no person merge in v1 |
| D7 | **Yes** | The owner asked for the least effort: three small migrations |
| D8 | **Yes** | The owner asked for a recommendation and took it: 150 links |

The questions as they were asked:

| # | Question | Recommendation | If no |
|---|---|---|---|
| D1 | Link job reads only articles naming ≥ 1 listed company and ≥ 1 other organisation? | **Yes.** ~$7 once and ~$3 a month, instead of ~$66 and ~$18 | Budget must be raised first; the pass alone is two-thirds of the $100 |
| D2 | Merge by legal name / reviewed alias, and remove a model-written ticker from any other name? | **Yes.** The ticker rule would fold Pertamina units into PGN | Owner vetoes ticker groups one by one (755 groups) |
| D3 | Build order M1 → M4, with G1 after the `group_divergence` backtest? | **Yes** | The tracker's order stands; first evidence comes last |
| D4 | Gate counts trigger events, uses a not-reacted baseline, and one primary window per detector (5 / 5 / 20 days)? | **Yes.** The 1.2×, n ≥ 50 and p < 0.0125 stay | The gate can pass on a handful of trigger days |
| D5 | A direction is printed only when the hint beats 50% (p < 0.05)? | **Yes** | Direction hints are shown from the start, labelled "hint" |
| D6 | v1 has no board links and no person merge? | **Yes.** Probe IDX company profiles as the later source | Person merge returns to the merge tool; board types stay in the prompt |
| D7 | Three small additive migrations (A1, A2, A3) instead of one? | **Yes.** A1 + merge + B can share one approval | One batch now, with tables that will change before use |
| D8 | Pilot check is 150 links with ≥ 20 each of supplier / customer / lender? | **Yes.** About 50 more rows to judge | 100 links, overall precision only |

## Price facts: answered 2026-11-18
The owner pointed at the price project (`Stock Signal 2.0`). It is a parquet lake, not a database; the six facts are on SYS-120 #297 and in the spec's "Inputs from the owner". **SYS-120 is unblocked.**
- **Owner decision (2026-11-18): IHSG gaps.** IHSG has no bar on 10 sessions where stocks traded (09-18, 09-24, 09-25, 10-14, 10-27..30, 11-02, 11-11). Fix them in the lake (springboard#45, widened), and keep AC1 (trading day = IHSG bar). The new SYS-120 AC5 makes the probe fail and name each gap. Rejected: a calendar from the share of the universe trading, which leaves holes in the market return; and accepting the gaps, which fall exactly where shadow logging starts.
- **Consequence:** SYS-120's live AC3 (and with it SYS-213's backtest) waits on springboard#45. The unit ACs do not.
- **Recommendation, not yet an AC:** SYS-213's report adds survivorship bias as a third caveat (the lake holds only today's listed tickers).

## Inputs the owner owed (answered 2026-11-18; kept for history)
SYS-120 #297, unchanged plus one:
1. Price DB access: host, database, a read-only user.
2. Are prices adjusted for splits and rights issues?
3. Volume and/or traded value?
4. Suspension or special-board status?
5. Does the price project already compute market-relative returns?
6. **New:** is the open price stored? (the entry price of a signal computed after the close)

M1's entity and KSEI work does not wait for these. The backtest and the shadow logging do.

## Not in scope
Unchanged from the spec: no recommendations, orders or automated trading; no intraday; no drawn graph; no people-to-people graph. Added for v1: no board interlocks, no person merge.

## Priority against the rest of the backlog
`backlog-priorities-2026-11-15.md` has this programme parked behind the arcs go-live (SYS-89, SYS-151, the flag flip). That order stands. Two things can start without competing for dev time: the owner's SYS-120 answers, and SYS-114 (the timestamp), which is small and loses a day of usable data for every day it waits.

## Reader copy
Every reader-facing signal line ends with "Bukan rekomendasi investasi." A detector not in `LINK_DETECTORS_PASSED` is labelled "eksperimen" on the web and never appears in the newsletter. Strings live in `core/web_copy.py` and `core/newsletter_copy.py`.

## 2026-11-19: KSEI file in hand; owner-group rule (owner aligned)
- **The file:** `data/ksei/peng-2026-10-00029-satu-persen.xlsx` (gitignored), as_of 2026-10-30, 7,149 rows over 961 issuers. The owner downloads it by hand every month. A Telegram reminder ("NewsAggregator KSEI Download Reminder") fires on the 7th at 09:00, and the runbook row is in OPERATIONS.md. Older months stay in the folder.
- **Decision (owner): an edge is a non-custodian holder with a stake >= 20% OR the issuer's own `CONTROLLER_OR_AFFILIATE` flag.** On the October file this gives 39 groups of >= 3 listed (26 with >= 20% alone). It recovers Djarum (BBCA 1 -> 3), Salim (2 -> 4) and Prajogo (5 -> 7). The custodian filter is mandatory because issuers flag their controller's nominee accounts (UOB Nominees, UBS AG Singapore). Without it, CPIN chains into Sinarmas.
- **Accepted risk:** consortium groups (Adaro + Saratoga + Merdeka + Triputra = 14). SYS-212 AC4's owner check names that group.
- **Why now:** SYS-213 forbids tuning on the backtest, so the rule is fixed before G1 runs.
- **Ticket changes:** SYS-121 AC5 (store the flag in `holder_kind`; custodian wins) and SYS-212 AC5 (an affiliate edge below 20%; a flagged custodian makes no edge). Both added before either contract froze. Evidence: EXPERIMENTS.md 2026-11-19, `scripts/experiments/probe_ksei_groups.py`.
- **Success measure (G1 input):** at least 30 groups of >= 3 listed on production at SYS-212 AC4, and none joined through a custodian.

## 2026-11-21: production loads done; G1 report exists; SYS-220 recommendation (proposed, awaiting owner)
- **Done (owner-approved, backup first):** 944/944 sectors on production; aliases 3,062 (+ POLL's KSEI spelling); KSEI re-ingest 6,863 relations, 65 stale removed. SYS-216/217/219 live ACs met; SYS-213 B1 clears with no code change, so it went back to QA (owner).
- **G1 result:** 12,596 events, statistic 0.979, p 0.9927, **FAIL** (EXPERIMENTS.md 2026-11-21). The owner's G1 call on #315 (SYS-213 AC4) is next and is the programme's real decision: with no edge in the price half, M2's group_divergence detector has nothing to ship.
- **SYS-220 (#490) problem:** the only person who runs `load_listed_companies.py` is the owner, by hand, when the IDX list is refreshed (new listings, renames). Today a refresh silently sets all 944 sectors to NULL. The one consumer, the backtest, then refuses loudly (all empty), so nothing wrong is published. The cost is a wasted run and a re-load step someone has to remember. It becomes a real risk once a live detector (SYS-129) reads sectors on a schedule.
- **Options:** (A) the company upsert stops overwriting a stored sector with an empty cell (`COALESCE(EXCLUDED.sector, listed_companies.sector)`): one SQL line, exactly the frozen AC1/AC2. (B) Remove the sector column from the company file and the loader, so sectors have one source: cleaner, but it changes the ticket's premise (an AC change) and touches SYS-116's tests. (C) Won't fix, with a runbook line "re-run load_listed_sectors after load_listed_companies": free, but a silent wipe stays one forgotten step away. (D) Chain the sector load into the company loader: it couples two owner files, and a new listing missing from the sector file would block the company refresh.
- **Recommendation: A, P2 as filed, released as `status: ready-for-dev` before the next IDX refresh.** About 30 minutes of dev time plus one QA round. Success: the AC1/AC2 integration tests pass, and after the next real refresh `count(sector)` on production equals what it was before, minus no rows. Not building: B's single source (revisit only if a second sector source appears), the chaining in D, and a sector-coverage alarm (the sector loader already prints "E of T have no sector").
- **2026-11-21 later (owner aligned):** SYS-220 released as `status: ready-for-dev` with option A. The owner asked whether A hides a sector change. It does not: the company file has never carried sectors, and changes arrive only through the sector file and its loader. **Parked until the G1 call on #315, and only if G1 goes ahead:** a sector-freshness ticket covering (1) a refresh step for `idx_listed_sectors.csv` from fresh IDX data, (2) `load_listed_sectors.py` naming each change (`ARGO: A -> B`), not just a count, and (3) a reminder like the monthly KSEI one. Evidence that changes happen: IDX reclassified ARGO, HRUM, PACK and MGNA in 2026. If G1 is dropped, it is not built.

## 2026-11-21: G1 decided (owner aligned with the PM recommendation)
- **Result:** `group_divergence` backtest FAIL: 12,596 events, 0.979× the same-sector not-reacted baseline (gate 1.2×), p 0.9927, direction 49.9%. Recorded on #315 (SYS-213 AC4).
- **Decision: continue, but only as far as G2.**
  - `group_divergence` is dropped; SYS-129 #306 is not built (left open for the owner to close as not planned).
  - M2 up to its gate: migration A2, SYS-122 #299, SYS-123 #300 pilot (150 links). Rewrite them in bounded form (`/write-ticket`) before release.
  - The paid pass SYS-124 #301 (~$66 + $18/month, two-thirds of the ~$100 SumoPod balance) waits for G2 and the owner's approval.
  - If the pilot fails G2, stop at "clean knowledge base + Terkait".
- **Why:** ten years of prices show no edge for the price half, so group_divergence has nothing to ship. The other two detectors (`second_order`, `rising_attention`) cannot be backtested; they need news links and a forward clock. The pilot is the cheap way to learn whether the links are good enough before money is spent. It also keeps what the owner values in links (D1: "We never know in the future that connection becomes matter").
- **Moved:** migration A3, SYS-127 #304 and SYS-131 #308 now come after G2. They serve second_order and rising_attention.
- **Sector freshness:** was parked "until G1"; it now parks until M4 (SYS-132). The gate's same-sector baseline for the remaining detectors needs current sectors.
- **Success for this step:** G2 is reached with a verdict: pilot precision >= 85% overall and >= 80% on supplier / customer / lender (pass, then the owner decides the paid pass) or below (stop). Pilot spend is reported before the pass is asked for.
- **Risk:** the pilot's 150 hand-checked links are the owner's reading time. If the owner has none, G2 stalls; QA can pre-label and the owner then spot-checks.
- **2026-11-21, M2 tickets rewritten in bounded form (PM):** SYS-221 #491 (migration A2: `articles.links_extracted`, `links_extract_attempts`, `last_link_error`), SYS-122 #299 (`extract_links`: 4 ACs, nine link types with no board types, a `state` per link, pure parts importable), SYS-123 #300 (pilot G2: 4 ACs; 150 precision rows with >= 20 each of supplier / customer / lender, plus 50 recall rows). The October texts are kept as comments. Two design calls:
  - The `entity_links` view leaves A2 for SYS-125: nothing reads it before G2.
  - **The pilot writes nothing to `entity_relations` or `articles`** (JSONL only), so a failed G2 re-runs on the same articles without a production write or a cleanup.
  - Not released yet: the owner releases them as `status: ready-for-dev`.

## 2026-11-21 (QA round): SYS-122 closed; SYS-123 pilot 2 approved (owner)
- **State:** SYS-122 #299 PASS (closed). SYS-123 #300 AC1-AC3 pass (AC3 LIVE on production, QA spent $0.0015); AC4 HELD because `sample` refused correctly: pilot 1 kept 538 links but only supplier_of 18, customer_of 15, lender_to 15 (< 20 each).
- **Owner decision 1: approve pilot 2 as the dev proposed.** `link_pilot.py run --per-group 80 --out reports/link_pilot_2.jsonl` (~560 articles, ~$0.13). Expected gated counts by linear scaling: ~33 / 28 / 28 (margin >= 8 each). It re-sends pilot 1's 301 articles (~$0.07 of it): accepted, because the draw is deterministic and avoiding it costs a code change worth more than it saves. Rejected: per-group 60 (~25/21/21, risk of a second refusal and paying twice); lowering the bar to 15 (one verdict would move a type 6.7 points around the 80% gate); parking G2.
- **Owner decision 2: the owner fills all 150 precision verdicts personally** (not QA pre-fill + 30-row spot-check). Strongest G2 evidence, no reviewer bias; costs ~1-1.5 h of the owner's reading. The 50 recall rows (`missed`) are reported, not gated, and are the owner's too.
- **Next steps, in order:** SDE runs pilot 2 off-peak (weekend or outside UTC 01-04/06-10) and `sample --pilot reports/link_pilot_2.jsonl` -> `tests/fixtures/link_handcheck.csv`; owner fills `verdict` (y/n) on 150 rows and `missed` on 50; SDE runs `score`, writes the EXPERIMENTS.md entry (score output, prompt version 9ffa27f, recall, pilot dollars 1 + 2); owner records G2 on #315; QA re-checks AC4 only.
- **If pilot 2 still leaves a gated type under 20:** stop and come back to PM; do not run a third pilot by default (the gated types come from other cue groups, so it signals a prompt/type-mix issue, not sample size).
- **Success for this step unchanged:** G2 verdict at >= 85% overall and >= 80% each gated type; total pilot spend (~$0.20) reported before the SYS-124 ask.

## 2026-11-21 (evening): G2 FAIL -- the programme stops at "clean knowledge base + Terkait" (owner aligned with CTO)
- **Result:** the owner's 150-row hand check of pilot 2 (prompt 9ffa27f): overall 0.567 (85/150), supplier_of 0.424, lender_to 0.500, recall 0.944. Gate: 0.85 / 0.80 / 0.80. Claude's independent read agrees on 142/150 (kappa 0.89). EXPERIMENTS.md 2026-11-21 G2 entry; #300; CTO analysis in `../cto/entity-links.md` (2026-11-21 evening).
- **Decision (owner, 2026-11-21):** stop. Even a revision that fixed every reversal and every jv_partner misuse reaches only 0.75 / 0.67 / 0.76.
- **Stopped, not built:** SYS-124 #301 (one-time pass, ~$66 + ~$18/month saved), SYS-125 onward for news links, second_order, rising_attention, SYS-127 #304, SYS-131 #308, migration A3, `/sinyal`, the M4 gate, and sector freshness (it was parked until M4). group_divergence was already dropped at G1 (SYS-129 #306).
- **Kept (built, on production):** one entity per listed company with aliases, sectors (`listed_companies`), KSEI ownership groups.
- **Terkait is NOT built (correction, 2026-11-21).** SYS-135 #312 is open, depends on SYS-125 and on SYS-123 passing, and its example mixes news links ("pemasok Antam") with group links ("satu grup"). With G2 failed, its news half has no input. A Terkait line from KSEI groups alone (a listed company in the same owner group as one the story names; no model calls) is still possible, but it needs SYS-135 rewritten. **Open question for the owner:** rewrite SYS-135 as group-only Terkait, or drop it. The SYS-122 link job stays in the code, unscheduled. The pilot tooling (`scripts/experiments/link_pilot.py`, `reports/link_handcheck_xlsx.py`, the guide) stays for a re-test.
- **Re-open only if:** a clearly stronger extraction model fits the SumoPod budget, or a named consumer of supplier/lender links appears. Re-test = pilot (~$0.13) + the owner's 1.5 h hand check, same gates.
- **Success measure table:** "Link precision, hand check" result = 0.567, FAIL (G2). "Link cost" = $0 (no pass). Total pilot spend ~$0.23.
- **Owner actions:** close SYS-124 #301, SYS-127 #304, SYS-131 #308, SYS-129 #306 as not planned. QA: SYS-123 #300 re-checks AC1, AC2 and AC4. A measured FAIL meets AC4.
- **Backlog:** with the programme's tail gone, the next PM release ranks the open lanes without it: SRC-47 AC3 / SYS-142 AC4 holds, the P3 lane, SYS-208, and the arcs watch.
- **2026-11-21 (evening, owner asked "so it will not be built?"):** M1 is built and on production (12 tickets closed: SYS-114..122, SYS-212, SYS-213, SYS-221). Nothing reader-facing is built: no `/entitas` (SYS-133), no Terkait (SYS-135), no `/sinyal` (SYS-134). The original investor need (news a price has not reflected) has no tested detector left. What can still ship at $0 in model calls, on the built foundation: (B) a group-only Terkait line in the newsletter (SYS-135 rewritten), about 1 dev day; (C) B plus an `/entitas` page from mentions, KSEI holders, group and sector, with no news links (SYS-133 rewritten), about 2-3 dev days; (A) nothing more. PM recommends B, and C only if the owner would look companies up. Awaiting the owner.

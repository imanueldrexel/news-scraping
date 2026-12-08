# ADR-036: Entity timeline as corpus-level event atoms merged by a cached pair judge

**Status:** accepted (owner, 2026-11-24; numeric defaults set by the R0-R5 research) · **Deciders:** owner, CTO, architect, PM · **Tickets:** research lane OPS-57 #515, SYS-236 #516, SYS-237 #517, SYS-238 #518, SYS-239 #519, SYS-240 #520, SYS-241 #521; build lane SYS-259 #549, SYS-260 #550, SYS-261 #551, SYS-262 #552, SYS-263 #553 (filed 2026-11-30)

**Status update (2026-11-30, night):** the owner confirmed the replacement acceptance: strict-panel purity LB >= 0.80 on 200 moments of a fresh draw (instead of 0.90 on 100); label faithfulness >= 0.95, `date_sanity` 100%, the cost cap and `/entitas` cold p95 < 1 s unchanged; a weekly live panel sample of 100 production moments with an off switch below LB 0.75. The build lane (tickets in `.10x/decisions/architect/entity-timeline.md`, section 2026-11-30 night, confirmed) goes to the PM.

**Status update (2026-11-30, later):** the owner prefers this design and judges the moments good enough (the dev purity result, 87/100 on dev A and 175/200 on the fresh dev B draw, is accepted in principle). The build lane goes ahead on the SYS-252 arm; the numeric acceptance that replaces the 0.90 purity gate, and the production monitor, are recorded in `.10x/decisions/architect/entity-timeline.md` (section 2026-11-30 night) and wait for the owner's confirmation before tickets are filed. ADR-038 (floor v0) is withdrawn and E4 is not needed.

**Status update (2026-11-30):** the build lane was never started. The dev purity gate failed in three rounds (SYS-241 LB 0.518, SYS-249 and SYS-252 87/100 at LB 0.805 against 0.90, SYS-254 87/100) and the frame amendment of 2026-11-29 was closed by SYS-255 and SYS-258 (pure moments frame-split 63-85% on two draws). Decisions 3-8 (atoms plus pair judge, branch cards, stable ids, labels) stay unbuilt and on hold pending E4 (story unit, `.10x/decisions/architect/entity-timeline.md`). The interim page is ADR-038 (floor v0), which uses only this ADR's syndication collapse, `evorg2` filter and salience formula.

## Context
- The owner wants a timeline of key moments per person or organisation on `/entitas`, with one moment per real-world occurrence (`.10x/decisions/product-manager/entity-timeline.md`). Mixed moments are the worst failure.
- In-house:
  - Cosine inverts related and unrelated events. Two KPK cases sit 0.20 apart; angles of one scandal sit 0.23-0.45 apart (SYS-67).
  - No floor separates "same thread" from "similar topic" (SYS-147).
  - An LLM asked to flag a mixed cluster returned `[]` (SYS-67).
- Current practice (`reports/Entity timeline current practice.md`):
  - No documented product lets an LLM draw cluster boundaries.
  - LLM-TLS (ACL 2024) gets 89.6 precision from a "same event?" judge on retrieval-blocked pairs. Asking the LLM to cluster a list directly scored F1 56.7 ± 16.
  - LLMs are weakest on borderline items (55-57%) and over-merge events that share a trigger.
- Budget: extraction spends ~$1.45 of its $1.50/day. The owner granted the timeline a separate $0.50/day plus $10 once.

## Decision
1. **Events are corpus-level.** One `events` table. An entity's timeline is a view: the events where the entity is central in ≥ 1 member, ranked by salience (report 1's formula).
2. **Purity comes from construction, not from the LLM.**
   - Atoms are complete-linkage clusters within a 72 h window, cut so that no dev hard-negative pair merges.
   - Hard vetoes on conflicting stated dates, key numbers and disjoint co-entities.
   - Syndication is collapsed first.
3. **The LLM only merges: the tree proposes, the judge approves** (amended 2026-11-24, owner).
   - Moments are the parents of a hierarchy whose leaves are the atoms. The atoms are a moment's **angles**, shown inside it (the owner's "one moment per occurrence").
   - Candidate merges come nearest-first from agglomerative clustering over atom centroids within the window.
   - Every parent merge is approved by a cached pairwise judge (argument by argument; unsure = different). Only a "same" is re-asked in the reverse order, so "different" and "unsure" cost one call. R4 may drop the reverse pass if order flips are < 3%.
   - **The judge compares branch cards, not single medoids** (review 2026-11-24): the medoid's headline and lead plus the union of stated dates, key numbers and core entities across the branch's atoms, built by code at $0.
   - **Window:** an atom joins a branch within 72 h of the branch's latest atom (a sliding gap). A branch spans at most 7 days.
   - **Fair share:**
     - Gate: any uncapped central PERSON/ORG entity with a timeline.
     - Debit once, to the most prominent eligible entity, at 15% of the cap.
     - Pairs with every gate entity capped go to a deferred queue, drained cap-free while budget remains.
     - The scheduler runs in rounds over the tree's proposal frontier.
   - **Card facts:** the medoid anchor plus facts in ≥ 2 atoms, matched by entity_id, number value and absolute date; branch-level vetoes use the card's facts.
   - Implementation spec: `adr_036_implementation_guardrails_fair_share_budget_branch_card_builder.md`, as amended in `.10x/decisions/architect/entity-timeline.md`.
   - A "different" or "unsure" verdict becomes a **cannot-link**, and the next-nearest merge is tried. A veto never blocks a true sibling higher in the tree.
   - Never transitive closure.
   - The judge spends `TIMELINE_DAILY_COST_LIMIT_USD` (0.50, `timeline:<model>`) most-salient first.
   - **When it is out of budget or down, untried merges stay split** (over-split, never mixed).
   - **Rejected:** taking parents by a distance cut with no judge. The SYS-67 inversion (two KPK cases at 0.20, angles of one scandal at 0.23-0.45) means every cut that joins the angles has already mixed the KPK cases.
   - R4 compares this with the top-k + medoid-join method on mixing rate, calls per day and duplicates.
4. **The label LLM is not the judge LLM.** Labels are written only for changed non-singleton moments, behind a deterministic name/number pre-check, with the headline as fallback.
5. **Stable IDs:** never-reused ids, Hungarian carry-forward on member Jaccard, freeze after 3 quiet days, and tombstones with successors.
6. **Event vectors are versioned day files, not FAISS**, so there is no run-lock or generation coupling. The encoder is chosen by R2 (multilingual-e5-large-instruct is the candidate).
7. **Nothing is precomputed at request time**: `/entitas` reads `entity_events ⋈ events` only.
8. Every numeric default is set by the R0-R5 research (`.10x/decisions/architect/entity-timeline.md`) before the build ticket, and the gates are run on fresh test entities (ADR-035).

## Consequences
- Every extra dollar buys recall, never risk. A zero-budget night degrades to over-split moments.
- One verdict serves every entity the two articles share. The cost is linear in articles, not in entities.
- Report 1's four-signal score with average linkage at 0.55, and its "LLM only on a 0.45-0.65 band", are superseded.
- Adds `datasketch` (and probably a 2.2 GB encoder), one migration (4 tables) and one nightly step.
- **Open (measured in R4/R5):**
  - whether the code-built branch card is as good as the raw lead, at about 55% fewer tokens (an LLM event line is tried only if both miss);
  - the order-flip rate;
  - veto recall loss;
  - whether $0.50/day fully merges a Prabowo-class entity: the budget replay at $0.25/$0.50/$1.00.
- **Review:** `adr_036_architecture_review_r4_evaluation_protocol.md` (2026-11-24; an external model). Items adopted: branch card, sliding gap, card arm, flip rule, veto loss, per-entity cap, budget replay, burst slice. Deferred: the 65/35 two-bucket pool. Not adopted as gates: mixing < 1.5% and fragmentation ≤ 1.4× (point estimates without reference labels; reported instead, per ADR-035).

## Alternatives rejected
- **Per-entity moments:** labels × entities, and inconsistent splits across pages.
- **Online incremental assignment:** order-dependent.
- **LLM clusters a list:** unstable, F1 56.7 ± 16.
- **Threshold-only clustering:** inverted by SYS-67.
- **BERTopic / HDBSCAN / Leiden:** BERTopic gives topics, not events; HDBSCAN leans toward big clusters; Leiden is GPL and needs Python ≥ 3.10 for the current releases.

# ADR-009: Entity links are relational tables over a listed-company anchor, fed by KSEI and a link job, and scored by a shadow-first forward test

**Status:** Accepted 2026-11-16. The owner answered the decision list in `.10x/decisions/product-manager/entity-links.md` (SYS-113 #290): yes to D2-D8, no to D1 (the link job keeps the spec's wide queue).
**Date:** 2026-11-16
**Feature:** entity-links (tracker #315; spec `.10x/specs/2026-10-11-entity-links-design.md`; review `.10x/reviews/2026-11-16-entity-links-review.md`)
**Author:** 10x-Team (PM + Principal Architect)

## Context
The owner wants to find listed IDX companies exposed to news their price has not reflected, using links between knowledge-base entities, and wants the newsletter to use the same links (owner decisions 1–9 in the spec).

Facts the design has to fit (EXPERIMENTS.md 2026-10-11 and 2026-11-16):
- 109,835 organisation entities; 755 tickers are held by more than one entity; a model-written ticker is wrong often enough to matter (Pertamina units under PGAS, `BSI` for BRIS, Garuda Indonesia with none).
- Supplier/customer wording is in about 3% of company-pair articles. Ownership is published monthly by KSEI for every holder above 1%.
- 190,342 extracted articles hold two or more organisations or people; 20,669 name a listed company and another organisation.
- Dense news exists only from 2026-09. Prices live in the owner's separate database.
- The LLM budget is about $100 in total; extraction uses about $36 a month.

## Decision
1. **Storage is Postgres tables and one materialised view.** `listed_companies`, `listed_company_aliases`, `entity_merges`, `entity_relations`, `entity_comention_weekly`, `link_signals`, view `entity_links`. No graph database. Paths are at most two steps and are computed in SQL or in memory over a few thousand listed-company edges.
2. **The anchor is the official list, not the model's ticker.** An entity belongs to a listed company only when its normalised name is that company's legal name or a curated alias, optionally followed by a branch word from a closed list. A model-written ticker on any other name is removed. One entity per ticker is enforced by a partial unique index after the merge. Rules are exact; nothing is matched by similarity.
3. **Merges are organisations only in v1, with an exact undo** stored in `entity_merges` (the merged-away row, re-pointed mention ids, deleted duplicate mentions in full, aliases added, tickers removed). People are not merged in v1.
4. **Ownership comes from KSEI** (`source='ksei'`), monthly. Custodian and nominee holders are kept and marked, never used as group edges. Groups are connected components over non-custodian stakes ≥ 20%, plus `subsidiary_of` / `same_group` news links once those exist.
5. **Typed links come from a separate job (`extract_links`, approach B)** over every extracted article that holds two or more organisations or people (the spec's queue; the owner declined the narrower one on 2026-11-16, because a link that touches no listed company today may matter later). The prompt gets the article and a numbered list of its resolved entities; a link must cite two list numbers, a type from a closed list, a state, and an evidence sentence that is a substring of the article. Board types are not extracted in v1.
6. **A link is well-backed by distinct evidence sentences**, not by article count: ≥ 2 distinct normalised sentences, or a KSEI row, with the last one inside 365 days and state `berjalan`.
7. **Prices are read, never copied.** `PriceSource` is an interface with a read-only implementation over the owner's database and an in-memory fake. `newsaggregator` stores only the snapshot each signal used.
8. **Signals are logged in shadow from the first detector on.** Each detector writes every candidate to `link_signals`; an outcome job fills returns as windows mature. Nothing reader-facing shows a detector until the owner lists it in `LINK_DETECTORS_PASSED`.
9. **The gate is a forward test on trigger events.** One primary window per detector, named in advance (`second_order` 5, `group_divergence` 5, `rising_attention` 20 trading days). Mean |market-adjusted return| ≥ 1.2 × a baseline of same-sector, same-date, unflagged, not-reacted stocks; n ≥ 50 trigger events; event-level bootstrap p < 0.0125. A direction is printed only when the hint beats 50% (one-sided binomial p < 0.05).
10. **Build order follows evidence, not layers:** ownership + prices + `group_divergence` first (it needs no news links and can be backtested on price history), then news links, then co-mention attention, then the gate.

## Alternatives Considered
| Alternative | Pros | Cons | Why not |
|---|---|---|---|
| Neo4j (the abandoned prototype's choice) | Native path queries; a drawn graph later | A second store to run, back up and keep consistent with Postgres; the run lock and migration discipline do not cover it | Two-step paths over a few thousand edges need no graph engine |
| Links inside the `extract_knowledge` prompt (approach A) | One call per article | Changes a prompt that 200k articles were extracted with; links would refer to raw names before resolution; cannot be re-run alone | Owner chose B (decision 5) |
| Link job only over articles naming ≥ 1 listed company and ≥ 1 other organisation (R1 of the review) | About $7 once and $3 a month instead of $66 and $18 | Links between two unlisted organisations are never stored | Owner, 2026-11-16: the connection may matter later |
| Merge by model ticker (the spec's rule) | Simple | Folds Pertamina units into PGAS; BCA Syariah into BBCA | Evidence in the 2026-11-16 probe |
| Fuzzy or embedding entity resolution | Catches "Bank BRI Tbk." variants | Plausible wrong merges that an exact undo then has to chase; no way to state the rule in a test | The alias list reaches the same names by an exact rule |
| Copy prices into `newsaggregator` | One database for signals | A second copy to keep adjusted and current; the owner's project owns that data | Snapshot per signal is enough to reproduce a number |
| Backtest every detector on history | Answer in days | Six dense weeks of news in October, about eleven now; today's graph applied to the past | Only `group_divergence` is price-only; it gets the backtest with the hindsight caveat labelled |
| Gate on candidates (the spec's n) | Reaches n = 50 sooner | Candidates of one trigger move together; the p-value is too small | R4 of the review |
| Build all layers, then the detectors (the tracker's order) | Each layer finished once | First evidence after ~20 tickets; forward clock starts last | R3 of the review |

## Consequences
- **Easier:** the first read on whether an edge exists comes at the end of M1; a wrong merge is prevented by rule rather than undone.
- **Cost:** the link pass is about $66 once and $18 a month at the measured $0.00035 a call, spread by a daily cap; it is recounted after the merge and approved by the owner before it runs (SYS-124).
- **Harder:** an alias list has to be curated once (seeded from data, reviewed by the owner) and kept when companies list or rename. Three small migrations instead of one.
- **Given up in v1:** board interlocks; person merging. Each has a named way back (IDX profile probe; a later merge ticket).
- **Slower gate:** counting trigger events instead of candidates makes n ≥ 50 take longer. That is the honest length of the test.
- **One-way doors:** none. Every table is additive, the merge has an exact undo, and the link rows can be deleted by `source`.

## Review triggers
- G1 (end of M1): the `group_divergence` backtest shows nothing → the owner decides whether M3/M4 are built at all.
- Link precision under 85% after two prompt revisions → revisit approach B's prompt shape or the model.
- The tier-3 share (tickers removed) above 20% of tickered mentions → the alias seed is too thin; extend before applying.

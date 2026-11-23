# ADR-034: Entity pages on canonical persons and organisations (registries first, bars pre-registered)

- **Status:** Accepted (owner, 2026-11-21 late)
- **Supersedes:** for the reader-facing remainder of tracker #315, ADR-009's M2–M4. Links from news are stopped at G2 (0.567).
- **Product:** `.10x/decisions/product-manager/entity-pages.md`. **Strategy:** `.10x/decisions/cto/entity-pages.md`. **Evidence:** EXPERIMENTS.md 2026-11-21 (fragmentation; concentration).

## Context
- Outside listed companies, entities are not canonical: KPK is 8 entities, "DPR RI" and "DPR" are separate, and a bare "Prabowo" is ambiguous with Listyo Sigit Prabowo.
- Person and organisation mentions are long-tailed: the top 500 hold 0.328.
- Entity pages, a co-mention rail and a group-only Terkait line need no typed relations, but they inherit every merge error.

## Decision
1. **Batch 1 is the top 500 persons and organisations by mentions.** Batch 2 (ranks 501–2000) runs only after batch 1 passes its hand check. Locations get no page.
2. **Keys before judgement:**
   - Organisations: ticker (`listed_companies`) or KSEI holder.
   - Government bodies, parties and people: a Wikidata QID, auto-accepted only when exactly one candidate of the right kind (P31 human / organisation) has a label or multi-word alias equal to the name.
   - The Wikidata cache is a file, so a run reproduces offline.
3. **Merge candidates** come from shared keys plus deterministic rules: "Name (ACR)" ↔ "ACR" ↔ "Name", honorific strip, "RI"/"Republik Indonesia" suffix, edit distance ≤ 1 on names of ≥ 12 characters.
4. **The LLM sees only the tie queue,** gated by a 200-pair pilot at ≥ 0.95. Otherwise the queue goes to the owner.
5. **Merges go through SYS-117's tool,** widened from listed companies to persons and organisations: dry run, `entity_merges`, exact undo, pg_dump first. Every merged name becomes an `entity_aliases` row pointing at the survivor.
6. **A single-word name is never merged globally.** At write time it maps to a full name only when its article names exactly one full-name entity that contains it.
7. **Resolve on write:** extraction looks every person and organisation name up in `entity_aliases` before creating an entity.
8. **Co-mention rail:** a nightly table over the last 90 days.
   - Pairs need ≥ 3 shared articles and ≥ 2 outlets, and are ranked by NPMI.
   - A LOCATION in ≥ 5% of the window's articles is excluded. A person or organisation is never excluded for frequency.
9. **Bars pre-registered 2026-11-21 before any result.** They change only through the owner and a new ticket.
   - Merge precision ≥ 0.95 (100 merges, mention-weighted, seed 20261121), with 0 Prabowo/Listyo cross-merges on 50 articles.
   - Page completeness ≥ 0.85 (30 entities, seed 20261121).
   - Rail hub/noise ≤ 20% of 250 judgements (25 anchors drawn with seed 20261121: 10 persons, 10 organisations, 5 listed companies). If it fails, the rail ships as same-story links. The floors are not re-tuned on the same anchors.
   - Terkait ≥ 0.9 on 50 lines.

## Amendment 2026-11-23: rail v2 (owner: the rail must go on; one experiment never decides it)
- **v1 (§8) failed its check:** 69/250 hub/noise (Claude as the owner's delegate, strict).
- **The owner changed the test, not the bar:**
  - ≤ 20% pooled over **5 fresh held-out draws** of 25 anchors (seeds 20261125..29, `data/rail_eval/draws.json`);
  - labelled by hand under `data/rail_eval/labelling_guide.md`;
  - the method frozen before any held-out rail (`data/rail_eval/final_method.json`).
- **Owner rule:** a credited source has no co-mention rail and is on no rail. The list is data-defined and frozen: `data/rail_eval/credited_sources.json`, 19 organisations credited in ≥ 15% of their sampled articles.
- **Rail v2:**
  - an article counts 0 when its `event_type` is market_movement, commodity_price or economic_data, or when it holds ≥ 6 organisations making up ≥ 60% of its entities;
  - pairs need ≥ 3 shared articles and ≥ 2 outlets;
  - the score is NPMI × ln(1 + shared articles);
  - the top 10 drops an entry whose normalised name contains, or is contained in, the anchor's or a higher entry's name, or shares an acronym or alias with them;
  - it also drops venue-named entries and credited sources.
- **Result:**
  - development (72 anchors): 0.085;
  - **held-out 156/1,202 = 0.130** (draws 0.102–0.152; anchor-cluster bootstrap 95% CI 0.094–0.171);
  - 1 of 122 anchors under 5 entries.
  - EXPERIMENTS.md 2026-11-23 has the detail.
- **Owner spot check and re-label (same day): rail v2 fails.**
  - The owner agreed with 40 of 50 labels; 9 of the 10 disagreements were in the lenient direction.
  - Re-labelled under the owner's reading (labelling guide, "Owner reading"): **318/1,202 = 0.265**, CI 0.218–0.313, every draw over 0.20.
  - SYS-234 is not built as specified. The rail goes back to research as v3, judged on fresh draws; ho1..ho5 are now development data.

## Consequences
- Pages for the top 500 come about a week after the start, not two weeks.
- The tail stays fragmented until batch 2.
- "Tokoh terpegah" is a separate decision, because it is a publication.
- Wikidata facts beyond the identifier stay gated.

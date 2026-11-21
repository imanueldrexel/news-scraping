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

## Consequences
- Pages for the top 500 come about a week after the start, not two weeks.
- The tail stays fragmented until batch 2.
- "Tokoh terpegah" is a separate decision, because it is a publication.
- Wikidata facts beyond the identifier stay gated.

# Entity pages: product decisions (PM, 2026-11-21)

Follows the stop of entity-links at G2 (`entity-links.md`, 2026-11-21 evening). Research: `reports/Products built on news entities.md` (deep research, 4 threads, notes in `research_notes/Products built on news entities/`). Measured state: EXPERIMENTS.md 2026-11-21 "Entity coverage and fragmentation outside listed companies". CTO: `../cto/entity-pages.md`.

## Problem
The owner reads Indonesian hard news (politics, economy, law, regional) every day and wants to follow **people, institutions and companies across all ~30 portals**. Today the archive can't answer "what has the news said about X lately, and who keeps appearing with X". The knowledge base has the mentions, but outside listed companies one entity is split into many: KPK is 8 entities, a bare "Prabowo" sits apart from "Prabowo Subianto" and is ambiguous with "Listyo Sigit Prabowo", and only 1,807 aliases exist across 290,000 entities.

## Who uses it
The owner, alone (the same user as the newsletter and Tanya Berita). There are no accounts and no public release. A public "tokoh terpegah" ranking would be a separate decision.

## Evidence (research)
- 15 of 18 shipped entity-news patterns need only mentions and co-mentions. Typed facts in shipped products come from registries or humans, never from news-extracted relations.
- No Indonesian portal or vendor offers a cross-portal page per person or company with a timeline and co-mentioned entities. Portals have single-outlet tag lists. Vendors sell PR dashboards (from Rp1.5M a month in 2021).
- Individuals use per-entity pages and filters, not global graph views.
- Off-the-shelf Indonesian entity linkers reach F1 0.42-0.58 (IndEL), so the fix is a curated alias table for the head entities.

## Scope (recommended, phased; awaiting the owner)
| Phase | Build | P | Effort | LLM |
|---|---|---|---|---|
| 1 | **Head canonicalisation**: merge the variants of the ~9,700 entities with >= 20 mentions (persons and organisations first), resolve bare mononyms per article (only when the same article names the full name), and add role words (Menkeu, Kapolri) as aliases only where the role holder is unambiguous for a dated range, else leave them. **Resolve on write**, so the nightly extraction stops making new variants. | P0 | 1.5-2 weeks | deterministic rules first; LLM only on an ambiguous queue, piloted on 200 pairs, hard cap |
| 2 | **`/entitas` page (C)**: search, a weekly mention sparkline, headlines filtered by aboutness (title or first two paragraphs), KSEI holders, group and sector for listed companies, and a co-mention rail ("muncul bersama di N artikel": >= 3 articles, >= 2 outlets, NPMI-ranked, hubs excluded, each with links) | P1 | 4-6 days | $0 |
| 2 | **Group-only Terkait line** (SYS-135 rewritten): for a top story on a KSEI-group company, other group members in this week's news | P1 | ~2 days | $0 |
| 3 | **Watchlist block** in the 5-minute edition: stories per watched entity, "new names this week", and spikes against an 8-week baseline | P2 | 2-3 days | $0 |
| 3 | **Entity-scoped Tanya Berita**: when the question names an entity, restrict retrieval to its articles, falling back when the set is small | P2 | 2-3 days | $0 |

## Success criteria
- **Phase 1:**
  - Alias-merge precision >= 0.95 on a 100-merge hand check weighted by mentions.
  - KPK becomes 1 entity.
  - 0 Prabowo/Listyo cross-merges on a 50-article spot check.
  - The share of head-entity mentions on canonical ids is reported before and after.
  - New variants created per night after resolve-on-write are reported, and the target is near 0 for head entities.
- **Phase 2:**
  - Co-mention rail: precision@10 on 25 stratified anchors (250 judgements), with hub or noise at most 20%. If it is worse, the rail shrinks to "same story" links.
  - Terkait: >= 0.9 on 50 hand-checked lines.
  - The owner opens at least one entity page a week outside the newsletter (server log).
- **Phase 3:**
  - The owner reads the watchlist block on >= 4 of 7 days.
  - Spikes rated useful >= 50%.
  - Entity-scoped Q&A: recall@5 with vs without the filter on 30 labelled questions.
- **Kill rule:** a feature unused for 4 weeks is removed.

## Not building
Typed relations from news (G2), graph visualisations, GraphRAG or LightRAG re-indexing, personalisation or recommendation, accounts, and public release. These are gated (each needs its own hand check first): a quote tracker (">= 0.9 attribution on 50 quotes"), Wikidata enrichment of the top few hundred persons, and a public weekly ranking.

## Risks
- **A wrong merge persists and poisons every page.** Exact rules first, then a dry run, the owner's review of the top merges, pg_dump, and SYS-117's exact undo.
- **Mononyms:** "Prabowo" means two people. It is resolved per article and never by a global merge.
- **Hubs** (Jakarta in about half of the articles) drown the co-mention rail: hub exclusion, NPMI and outlet floors.
- **Without resolve-on-write,** the merge rots nightly.
- **Owner reading time** for the hand checks: about 1 h for phase 1 and about 1 h for phase 2.

## Status
Proposed 2026-11-21, awaiting the owner's alignment. Tickets are not filed yet (they go through `/write-ticket` once aligned). SYS-133 #310 (`/entitas`) and SYS-135 #312 (Terkait) get rewritten in bounded form, and new tickets are filed for phase 1.

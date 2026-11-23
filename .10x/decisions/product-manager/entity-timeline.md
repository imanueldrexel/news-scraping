# Entity timeline ("Linimasa"): product decisions (PM, 2026-11-24)

Interview with the owner, 2026-11-24. Research: `reports/Entity timeline event salience.md` (notes in `research_notes/Entity timeline event salience/`). Probe: EXPERIMENTS.md 2026-11-24 "Why Sugiono's /entitas page shows no old news".
Builds on `entity-pages.md` (ADR-034). The timeline is a section of `/entitas` (SYS-133).

## Problem
The owner opens a person's or an organisation's `/entitas` page and wants to see **what that entity said and did over time**. The page shows only the latest 20 headlines and a 26-week chart, so a long-serving figure looks as if they only have recent news (owner's example: Sugiono).

The probe found two causes:
- **The archive itself is shallow.** It is news-sitemap driven and really begins ~2026-09 (42k, 93k, 74k articles in Sep, Oct, Nov; ~100-1,000 a month before 2026). Sugiono has ~110 mentions from 2022-12 to 2026-08, then 1,143 since September.
- **The page flattens what exists.** It is a list, not a story.

Sugiono is not fragmented: one entity, 4238, holds 1,254 mentions.

## Who uses it
The owner, alone. There are no accounts and no public release.

## Decisions (owner, 2026-11-24)
1. **The goal:** a timeline of key moments. Each moment is a cluster of the entity's articles over time (temporal event clustering, topic detection and tracking), **not** a list of articles.
2. **Depth: what the archive has.** No backfill in v1. The timeline deepens daily.
3. **Moment display:** date range, a **short generated label** (≤ ~12 words), N articles · M portals, and links (scope B). No per-moment summary.
4. **Coverage:** every person or organisation page with enough central articles. The floor (~20) is set in research. Below it, the page says there is too little news for a timeline.
5. **Membership:** only articles where the entity is **central** (headline or first two paragraphs, the page's existing headline rule).
6. **Worst failure:** **mixed-up moments**, two events in one moment. Purity is the gate. Label faithfulness is a hard bar too (standing rule: no false fact).
7. **Salience scoring (owner asked, research confirmed):** rank and filter moments by independent volume, outlet diversity and velocity relative to the entity's own baseline, plus later refer-back coverage. Salience decides what is shown; it cannot fix a mixed moment.
8. **Order:** research experiment now (offline, alongside the queue). The build ticket is released after SYS-133 passes QA.

PM refinement, not an owner choice: moments and labels are **built nightly, incrementally**, not on first open, so the page keeps SYS-133's < 1 s cold bar (#510).

## Scope B (what v1 includes)
| Part | What | P |
|---|---|---|
| Syndication collapse | Near-duplicate copies become one canonical article (earliest wins). This also gives free must-link pairs for tuning. | P0 |
| Clustering | Per entity, a batch over a time window with four pair signals: MiniLM lead cosine, title TF-IDF without the entity's own names, overlap of the *other* entities, and time. Pairs with no shared co-entity or title keyword are never joined. Average linkage at a strict cut. An LLM "same event?" judges only borderline merges for prolific entities. Never the newsletter's 0.70 cut unchanged. | P0 |
| Salience | `S = ln(1+V) × F_div × F_burst × F_ret`. V = canonical volume, ≤ 3 per outlet. F_div = effective outlets. F_burst = Kleinberg binomial burst against the entity's own 28-day share, s = 2, γ = 1, shrunk baseline. F_ret = later outlets referring back, not applied to clusters too recent to have any. Floors: ≥ 2 outlets (or 1 plus a refer-back), V ≥ 2. Display: ≤ 1 moment per entity per day, top 3 per week plus the entity's 90th percentile, cap ~12 a month. | P0 |
| Label | One LLM label per new or changed moment, nightly, under the existing daily cap. A refused label shows the moment's representative headline instead, never a blank. | P0 |
| Page | A "Linimasa" section on `/entitas`, newest first, back to the archive's start. | P0 |

All numbers above except Kleinberg's s and γ are **proposals**. Each is set by a dev-draw experiment (the report's last table), per ADR-035.

## Success criteria (pre-registered; measured in research on dev draws, then on a fresh seed before the build ticket)
- **Precondition, judge calibration:** the panel flags ≥ 95% of spliced two-event moments and wrongly fails ≤ 3% of pure anchors (kappa reported). Without this the gates are blind or unreachable.
- **Gate 1, moment purity:** both judges say every member reports one event. One-sided 95% Wilson lower bound **≥ 0.90**: n = 100 non-singleton moments with ≤ 5 fails (n = 58 with ≤ 2 for a first look), stratified by entity prominence. "Insufficient information" counts as a fail.
- **Gate 2, label faithfulness:** a script checks every number (by value, as SYS-87 does) and every name in the label against the member articles; then strict-AND judging of support and aboutness. Wilson lower bound **≥ 0.95**: n = 118 with ≤ 2 fails, on the same draw.
- **Gate 3, date sanity** (`live:` script): 100% of moment dates lie within their members' publication span.
- **Reported, not gated:**
  - duplicate-moment rate (each moment against its nearest same-entity neighbour), the v2 gate candidate;
  - article-weighted pairwise precision;
  - share of consecutive moments one day apart (the reference is 0.03);
  - cluster size and singleton share;
  - salient-coverage proxy;
  - salience ablation (V only, +div, +burst, +ret), compared by the panel on paired timelines;
  - LLM cost per night.
- **Use:** the owner opens a timeline at least once a week (server log). Kill rule: a feature unused for 4 weeks is removed.
- No hand checks (ADR-035). No ROUGE, Date-F1, NMI or ARI: they need reference timelines or clusters.

## First experiment (research, before any build ticket)
1. A **purity sweep on the top 20 entities**, where mixing will happen.
2. Build syndication collapse first.
3. Silver pairs:
   - "same event" = syndicated copies;
   - "different event" = same-entity, same-day articles with no shared co-entity.
4. Spliced moments prove the judges can see mixing.
5. Pick the loosest cut whose judged impurity upper bound clears the bar, then check over-splitting.

Salience ablation comes after purity holds. Log everything in EXPERIMENTS.md.

## Not building (v1)
- Per-moment summaries.
- Backfill of old news.
- Alerts or a watchlist.
- Location timelines.
- Timelines in the newsletter or Tanya Berita.
- Moments from passing mentions.
- Hand-editing moments.
- Scoring against Wikipedia or any external timeline.

## Risks
- **Prolific entities mix same-day events.** Prabowo is in ~10% of articles. Embeddings and time alone merge them. Counter: the four-signal score, a strict cut, the LLM on the borderline band, and purity sampled by prominence tier. ENTITIES shows quality sags most for the most-covered entities.
- **Fragmentation is the likelier failure** (published systems over-split 276-873 vs 222 gold clusters). It is reported as the duplicate rate, the v2 gate candidate.
- **Fragmented entities** lose moments until SYS-225's merges. Research on merged entities.
- **Date-mention trap:** counting the "Jakarta, Senin (23/11)" dateline turns refer-back into a publication count. Only count later articles' references, and verify house styles on the store.
- **Thin timelines** from the 3-month archive. The floor hides them, and they grow.
- **No Indonesian benchmark exists.** Public sets (ENTITIES, SemEval-2022 Task 8) are sanity checks only.

## Status
- 2026-11-24: owner aligned on this file. Next: CTO/architect design the research experiment (purity sweep, top 20 entities). Build ticket after SYS-133 PASS. No ticket filed yet.
- 2026-11-24 (later): CTO + architect design done (ADR-036 proposed). Owner: one moment per occurrence; TIMELINE $0.50/day + $10 history. The clustering row of the scope table is superseded by `../architect/entity-timeline.md` (judge decides merges, atoms are complete linkage; the 0.55 average-linkage cut and the 0.45-0.65 band are dropped).

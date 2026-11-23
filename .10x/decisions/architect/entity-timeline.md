# Entity timeline (Linimasa): architecture and research design (architect, 2026-11-24)

**Status:** Proposed. ADR-036 (`.10x/adrs/036-entity-timeline-event-atoms-and-pair-judge.md`). The build waits for the research (R0-R5) and SYS-133.
**Inputs:**
- PM: `../product-manager/entity-timeline.md`.
- CTO: `../cto/entity-timeline.md`.
- Research: `reports/Entity timeline event salience.md` (academic) and `reports/Entity timeline current practice.md` (2024-2026 practice; it overturns parts of the first).

## Requirements
**Functional:**
- Per person or organisation with ≥ ~20 central articles, a newest-first list of moments.
- A moment is **one real-world occurrence** (owner 2026-11-24: the angles of one scandal on the same days are one moment).
- Each moment shows its date range, a label, N articles and M portals, and links.
- Moments are built only from articles where the entity is central (title or L1).
- Moments are ranked and filtered by salience.

**Non-functional:**
- **Never mix two events.** This is the gate. Over-splitting is the tolerated failure.
- A label is never a false fact.
- `/entitas` cold p95 < 1 s (#510), so no LLM call and no clustering at request time.
- **LLM:** a separate `TIMELINE_DAILY_COST_LIMIT_USD = 0.50`, logged as `timeline:<model>`, plus a one-off $10 for history (owner 2026-11-24). Extraction keeps its own $1.50 cap, which it already spends at ~$1.45/day.
- Nightly, inside the 21:00 extraction job's window.
- Python 3.9 venv, CPU only.

## Landscape (measured 2026-11-24)
**Volumes:**
- ~2,000 extracted articles a day.
- 7,142 persons and organisations have ≥ 20 mentions, 460 have ≥ 242, and 101 have ≥ 1,000.
- Prabowo: 243 articles a day on average, 1,057 at peak.

**In-house facts that decide the design:**
- SYS-67: two unrelated KPK cases sit 0.20 apart, while angles of one scandal sit 0.23-0.45 apart.
- SYS-147: no cosine floor separates "same thread" from "similar topic".
- SYS-67's grouping prompt returned `[]` for a cluster that held two KPK cases. An LLM merges clean pieces, but it does not spot contamination.

**Reuse:**
- `judge_panel` (OPS-53/54/55: strict AND, Wilson bounds, calibration).
- Per-feature cost caps (`LINKS_`, `TIEBREAK_`).
- The `build_comentions.py` nightly step, the precedent for a nightly derived table.
- `story_words.py` (content words and names) and the SYS-87 number-by-value check for the label pre-check.
- `encoder.json` revision pinning (SYS-61).
- MiniLM L1 vectors in NEWS_L1 (read-only here).

**Stack:**
- The venv already has scikit-learn 1.6.1 (complete linkage), scipy (Hungarian), faiss 1.11 and sentence-transformers 5.1.2.
- New for the build: `datasketch==2.0.0` (MIT; supports 3.9).
- Probably new: `intfloat/multilingual-e5-large-instruct`, ~2.2 GB. R2 decides.

## Alternatives
| | A. Corpus-level events, entity view (**recommended**) | B. Per-entity moments | C. No judge (vector atoms only) |
|---|---|---|---|
| Unit | One `events` table for the whole corpus; an entity's timeline = events where it is central in ≥ 1 member | A separate clustering per entity pool; the same occurrence is a different moment on each page | Strict complete-linkage atoms, labelled |
| LLM cost | One verdict per article pair, reused by every entity; one label per event | Pair cache reusable, but labels × entities, and splits can disagree between pages | Labels only (~$0.10/day) |
| Consistency | The Beijing visit is the same moment on Sugiono's and Wang Yi's pages | Can differ per page | Same as A |
| Risk | The corpus-wide candidate count is the cost driver | More labels; incoherent across pages | Prolific entities show one event as several moments |
| Role | Build target | Rejected | **A's degraded mode** when the budget is gone or the judge is down; built in, not a separate design |

Incremental online assignment (Event Registry style) is rejected. It is order-dependent and needs merge passes. A nightly recluster of the active window avoids both.

## Recommended architecture (A)

### Data flow (nightly, after extraction and co-mentions, in `run_scheduled_extraction.py`)
```
articles (new, extracted) ─► 1 event vectors (EVENT_VEC/, versioned)            no LLM
                           ─► 2 syndication collapse (MinHash + cosine)          no LLM
active window (last 72 h of members + new) ─► 3 atoms: complete linkage + vetoes  no LLM, pure by construction
                           ─► 4 tree: agglomerative merges over atom centroids, nearest-first (co-entity block)
                           ─► 5 each proposed parent merge -> pair judge (medoid vs medoid), cached ($0.50 cap)
                                  "same" -> build the parent; "different"/"unsure" -> cannot-link, try the next nearest
                           ─► 6 moments = parents; atoms = their angles (no transitive closure; untried = split)
                           ─► 7 stable IDs: Hungarian on member Jaccard vs last night; freeze after 3 quiet days
                           ─► 8 labels for changed non-singletons + fact pre-check; else headline
                           ─► 9 salience + entity_events rebuild ─► /entitas reads (SELECT only)
```

### Components and boundaries
| Module | Owns | Pure? |
|---|---|---|
| `core/event_vectors.py` | Embeds title + lead with the R2-chosen encoder and instruction. Writes `EVENT_VEC/<yyyymmdd>.npz` (ids + float16) and `EVENT_VEC/encoder.json`. Refuses to mix revisions. | I/O at the edges |
| `core/syndication.py` | Canonical groups: earliest publication wins; copies count toward volume, not toward outlets. | pure |
| `core/event_atoms.py` | Complete linkage at the R3 cut. Hard vetoes: conflicting stated dates, conflicting key numbers by value, disjoint non-target co-entities. | pure |
| `core/event_judge.py` | The "same event?" prompt: argument by argument; unsure = different; both orders for "same"; strict JSON. Has a budget, a cache and a resumable queue. | LLM through `Summarizer`/`ask_json` |
| `core/event_moments.py` | Judge-gated agglomeration: a nearest-first merge queue over atom centroids, cannot-links from vetoes, parents = moments, atoms = angles. Also the ID carry-forward, freeze, tombstones and successor links. The judge is injected, so the module stays pure. | pure |
| `core/moment_label.py` | One call per changed non-singleton moment. Pre-check: every name (`story_words`) and number (by value) must occur in a member. On a refusal, the medoid headline. | LLM |
| `core/moment_salience.py` | The report 1 formula (canonical V, D_eff, Kleinberg burst against the entity's own share with s=2, γ=1, refer-back) plus display rules. | pure |
| `scripts/build_timeline.py` | The composition root: run lock aware, one `crawl_log` row `task='timeline'`, a Telegram line, exit 1 on failure. | |
| `web/entity_pages.py` | Adds `_timeline(store, entity_id)`: one SELECT on `entity_events ⋈ events`. | SELECT only |

Event vectors are **not FAISS**. They are day files, read per window, so the run lock and the SYS-53/56 generation machinery do not apply. Each write is a temp file plus rename. Batch clustering needs no ANN index: a 72 h window is about 6k articles, and the per-day blocks are smaller still.

### Data model (one migration, `scripts/migrate_entity_timeline.sql`; DBT-22 applies)
- `events`:
  - ids: `event_id bigserial` (never reused), `status` (active / frozen / retired), `successor_id`;
  - dates: `first_date`, `last_date`, `event_date` (most-mentioned date, else the average; never the earliest);
  - label: `label`, `label_member_hash`, `label_model`, `label_refused`;
  - counts: `n_articles`, `n_canonical`, `n_outlets`;
  - `updated_at`.
- `event_members`: (`event_id`, `sitemap_id` unique, `canonical_sitemap_id`, `atom_key`).
- `event_pair_verdicts`: (`a_sitemap_id` < `b_sitemap_id`, `prompt_version`, `verdict` same / different / unsure, `orders_agree`, `model`, `created_at`), unique on (a, b, prompt_version). This is the cache, and rejections are kept.
- `entity_events`: (`entity_id`, `event_id`, `central_count`, `salience`, `shown`), rebuilt nightly the way `entity_comentions` is.

### Budget and rationing
- `TIMELINE_DAILY_COST_LIMIT_USD = 0.50` for spend under `timeline:` (judge and labels).
- **Order:** cache hits ($0); then labels for moments that are already merged; then judge pairs in descending atom salience, so top entities are merged first.
- **When the cap is reached:** stop and leave the rest split. The next night resumes the queue.
- **History:** `build_timeline.py --history --budget 10`, one time, newest first, top-460 entities first.
- Event-line extraction is **not** in v1. R4 tests whether it is worth adding to the extraction call; that would be a separate ticket with its own extraction cost.

### Failure modes
| Failure | Effect | Guard |
|---|---|---|
| Judge down or budget gone | Pairs unjudged | Atoms stay separate moments (over-split, never mixed); the queue resumes |
| Chaining through a bridge article | Two events merged | Complete-linkage atoms; every parent merge judged medoid-to-medoid; no transitive closure |
| Tree order dependence | An early approved merge shapes later ones | Every merge is still judged; cannot-links re-route the queue; R4 measures the effect of shuffled order |
| Hot-entity mega-moment | A Prabowo blob | Alarm when the largest moment's share of an entity-day exceeds its trailing p95; moment span cap ~72 h; later developments become new moments |
| Same trigger, different arguments | LLM over-merge | Vetoes (dates, numbers, co-entities); an argument-by-argument prompt; both orders |
| Contamination-blind judge (SYS-67) | Gate blind | Precondition: the panel flags ≥ 95% of spliced moments |
| ID churn | Stale labels, page flicker | Hungarian carry-forward (Jaccard ≥ 0.5); label cache keyed by member hash; carry-forward share in the Telegram line |
| Encoder or revision change | Thresholds silently invalid | Versioned EVENT_VEC with `encoder.json`; a refusal on mismatch; the frozen dev pair set re-scored on any change |
| Job crash mid-run | Partial state | Compute in memory, write all of stage 7-9 in one transaction; the previous night stays live |
| Label hallucination | False fact | Deterministic pre-check, then the headline fallback; the gate run judges faithfulness |

## Research experiment (before any build ticket; ADR-035)
All of it runs offline under `scripts/experiments/timeline_*.py`, with an EXPERIMENTS.md entry for each stage. Spend is logged `eval:` and estimated at **$3-5**.

**New `judge_panel` tasks:**
- `event_pair` (same event?);
- `moment` (purity: every member reports one occurrence);
- `moment_label` (support + aboutness).

**R0, draws:**
- 30 dev entities, seed 20261124, stratified 10 / 10 / 10 by tier: ≥ 1,000, 242-999 and 20-241 mentions.
- The last 60 days of central articles.
- The test entities are a fresh draw from the remaining entities, made only for the gate run. Dev and test never share an entity.

**R1, syndication:**
- MinHash Jaccard ≥ 0.8 against cosine ≥ 0.95 with title Jaccard ≥ 0.6, both within ±24 h.
- The panel judges 100 merged groups of each rule.
- Report the Indonesian syndication rate (no source has it).

**R2, encoder:**
- Silver pairs, confirmed by `event_pair` at the Wilson bound:
  - ~300 positives: cross-outlet, non-copy, ≤ 48 h;
  - ~300 **hard negatives**: same entity, ≤ 48 h apart, disjoint non-target co-entities and numbers.
- Arms:
  - stored MiniLM L1;
  - e5-large;
  - e5-large-instruct with an event instruction, and with a topic instruction as the control;
  - bge-m3 (optional, another 2.2 GB).
- Metric: hard-negative AUC.
- Adopt instruct only if it beats both incumbents beyond the dev CI.

**R3, atom cut:**
- Sweep the complete-linkage cut on the R2 winner until no hard negative merges.
- Report atom sizes, the singleton share and the pairs left for the judge, per tier.

**R4, judge:**
- Judge-model mixing rate: "same" verdicts on panel-confirmed hard negatives, with unsure = different.
- Recall on positives.
- Arms: title + lead vs title + lead + an LLM event line generated for the dev items only.
- **Moment-formation arms** (amended 2026-11-24):
  - (a) **tree proposes, judge approves**: nearest-first agglomeration with cannot-links (primary);
  - (b) top-k = 8 candidates + a medoid join.

  Compare mixing in the resulting moments, judge calls per day per tier, and the duplicate rate. Also check (a)'s order dependence: re-run with the merge queue shuffled within ties and report how much the moments change.
- Calls per day and $ per day at the 72 h window, projected for each tier.
- The production judge (one model) must not be the label model. The panel stays two-family, strict AND.

**R5, end to end on dev:**
- Run the full pipeline over 60 days with a simulated $0.50/day.
- Judge calibration: ≥ 95% of spliced moments flagged, ≤ 3% false fails on syndication-pure moments, kappa reported.
- Purity: LB ≥ 0.90 on 100 non-singleton moments with ≤ 5 fails.
- Labels: LB ≥ 0.95 on 118 with ≤ 2 fails.
- Date sanity 100%.
- Reported: the duplicate rate, the adjacent-day ratio, the salience ablation, the largest-moment alarm and the cost.

**Gate run:** R5 repeated on the fresh test entities. A PASS releases the build ticket. A FAIL starts a method search on dev (owner rule: one check never decides a required feature); the bar is never lowered.

## Migration path
1. Research R0-R5 (this file).
2. ADR-036 accepted with the measured defaults.
3. The build tickets after SYS-133 PASS:
   - (a) vectors + syndication + atoms;
   - (b) judge + moments + IDs;
   - (c) labels + salience + `entity_events`;
   - (d) the `/entitas` section.
4. The history run ($10).
5. QA gates (`live:` panel runs).

Nothing touches NEWS_L1/L2, extraction or the newsletter.

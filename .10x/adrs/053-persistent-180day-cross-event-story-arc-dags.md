# ADR-053: Persistent 180-day cross-event Story Arc DAGs chain multi-month sagas via EVENT_VEC, transitive reduction, and retrospective_factor activation

**Status:** proposed (2026-12-19) · **Deciders:** owner, architect, PM · **Tracker:** #708 · **Tickets:** SYS-340 #706 · **Related:** ADR-016, ADR-035, ADR-036, ADR-040, ADR-041 (`SYS-320` #680), `#336`, `#340`, `#426`

## Context

ADR-036 clusters articles into sharp 7-day canonical `events`, which works cleanly for breaking stories—but major Indonesian corporate, regulatory, and enforcement sagas (such as Danantara's launch and governance overhaul, OJK market-manipulation investigations, or a multi-month RUU debate) unfold across 30 to 180 days as discrete episodes. Meanwhile, `newscrawler/core/moment_salience.py:68` already implements `retrospective_factor(refer_back_outlets)` to boost foundational moments that later stories refer back to, yet every caller currently passes `0`. This ADR builds persistent, corpus-wide 180-day Story Arc Directed Acyclic Graphs (`story_arcs`, `story_arc_edges`) using existing `EVENT_VEC` vectors, anti-hub IDF-Jaccard entity overlap, `networkx.transitive_reduction`, and a hard-capped borderline pair judge (`<= $0.15/day`)—explicitly separate from ADR-016's 30-day newsletter story arcs (`#336`, `#340`, `#426`). Think of it like assembling individual newspaper front pages from the past six months into chronological case folders with clean parent-to-child arrows: you see the exact chain from initial investigation to indictment to verdict without tangling every unrelated KPK arrest into one giant folder.

Verified baseline measurements on `newsaggregator` at `HEAD 78a2ccf` / `51df3f5` (read-only audit; logged in `EXPERIMENTS.md` `2026-12-19`):
- **Existing zero-cost event embeddings & history span:** `events` = `50,774`, `event_members` = `105,987`, with daily `1024-d` float16 unit-normalized `intfloat/multilingual-e5-large` vectors already persisted in `EVENT_VEC/<yyyymmdd>.npz` across `39` days (**`2026-11-10..2026-12-18`**). Earliest feasible full 180-day window is **`2027-05-09`**; until then the builder operates on the available `events` span (`window_days >= 30`, recorded per run) or an explicit costed backfill.
- **Dormant salience hook (`moment_salience.py:68`):** `retrospective_factor(refer_back_outlets)` is already written, unit-tested, and sitting idle at `0` because no cross-event temporal link table exists yet.
- **Explicit separation from ADR-016 newsletter arcs (`#336`, `#340`, `#426`):** ADR-016 builds short 30-day narrative arcs exclusively for daily newsletter prose continuity (gated by `#340` `SYS-150` blind A/B and `#426` `SYS-196` fact-gate lexicons). ADR-053 builds persistent up-to-180-day corpus/entity DAGs over ADR-036 `events` for `/entitas` timelines, investigative research, and SVG swimlanes—never modifying or blocking ADR-016.
- **Latency & host schedule (`EXPERIMENTS.md` `2026-12-19`):** `/entitas` sits at `908 ms` cold p95 (`SYS-262`, `check_timeline_p95.py < 1,000 ms`; `189.8 ms` post-Qdrant cutover); live web commit is `2.43 GB` with `13.12 GB` free RAM. All arc DAG joins are precomputed nightly inside **`22:20–01:00` WIB** (after `21:00→22:16` extraction/timeline) and read via indexed keys with `SET LOCAL jit = off`.

## Decision

1. **Additive 180-day Story Arc DAG schema (`scripts/migrate_story_arc_dags.sql`, `SYS-340` #706).**
   - Create three additive Postgres tables:
     - `event_centroids(event_id BIGINT PRIMARY KEY REFERENCES events(event_id), event_date DATE NOT NULL, vector_fp16 BYTEA NOT NULL, idf_entity_ids BIGINT[] NOT NULL, canonical_outlet_count INT NOT NULL, updated_at TIMESTAMPTZ NOT NULL DEFAULT now())`;
     - `story_arcs(arc_id BIGSERIAL PRIMARY KEY, root_event_id BIGINT NOT NULL REFERENCES events(event_id), title TEXT NOT NULL, anchor_entity_ids BIGINT[] NOT NULL, start_date DATE NOT NULL, last_date DATE NOT NULL, event_count INT NOT NULL, updated_at TIMESTAMPTZ NOT NULL DEFAULT now())`;
     - `story_arc_edges(arc_id BIGINT NOT NULL REFERENCES story_arcs(arc_id), parent_event_id BIGINT NOT NULL REFERENCES events(event_id), child_event_id BIGINT NOT NULL REFERENCES events(event_id), cosine_sim DOUBLE PRECISION NOT NULL, idf_jaccard DOUBLE PRECISION NOT NULL, link_method TEXT NOT NULL CHECK (link_method IN ('deterministic_high','judge_verified')), created_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY (parent_event_id, child_event_id), CHECK (parent_event_id <> child_event_id))`.
2. **Nightly 180-day temporal DAG builder (`scripts/build_story_arc_dags.py`).**
   - **Candidate generation (`EVENT_VEC` `faiss.IndexFlatIP`):** Compute/update unit-normalized event centroids in `event_centroids` over canonical `EVENT_VEC` vectors (`< 100 MB` in-memory `faiss.IndexFlatIP` for up to 180-day window; zero encoder reload) nightly inside `22:20–01:00` WIB and retrieve temporally earlier neighbors (`1 <= child_date - parent_date <= min(180, available_window_days)` days, reaching full 180d on **`2027-05-09`** and operating on available span `>= 30d` prior) guaranteeing strict temporal acyclicity (`parent_date < child_date`).
   - **Anti-hub IDF-Jaccard & recurring-series guards:**
     - Weight shared `SYS-320`-cleaned entities (`CLEAN_ENTITY_TYPES = ('PERSON', 'ORGANIZATION')`) by inverse document frequency (`idf_jaccard`), discounting mega-hubs (`Prabowo`, `KPK`, `Kejagung`, `OJK`, `BEI`, `Polri`) so two completely separate KPK corruption cases that share only `KPK` + `korupsi` vocabulary **never** merge (`0` cross-case KPK merges);
     - Suppress recurring periodic series (daily gold/IHSG/rupiah recaps, weekly weather/commodity updates) via periodic-template title/entity-cadence detection.
   - **Tiered edge acceptance + cached borderline judge (`<= $0.15/day` hard cap):**
     - High-confidence band (`cosine >= 0.84` AND `idf_jaccard >= 0.45`): accept deterministically (`$0`);
     - Borderline band (`0.74 <= cosine < 0.84` AND `idf_jaccard >= 0.30`): look up cached verdict first (`story_arc_pair_cache`), calling the lightweight LLM pair judge only on uncached pairs up to a **hard `<= $0.15/day` spend cap** (remaining pairs defer to the next night or stay unlinked).
   - **Transitive reduction (`networkx.transitive_reduction`):** Collapse redundant transitive shortcuts (`A -> B -> C` drops direct `A -> C`) so every stored arc is a clean, readable minimal DAG.
3. **Activate dormant `moment_salience.retrospective_factor()` (`SYS-340` #706).**
   - Compute each event's inbound refer-back outlet count from `story_arc_edges` (`SUM(child.canonical_outlet_count)` across verified descendants) and pass it into `moment_salience.retrospective_factor(refer_back_outlets)` so foundational moments that spawned months of follow-up coverage surface automatically on `/entitas` timelines without pushing cold `/entitas` p95 above `1,000 ms`.
   - **Resource & cost budget:** Hard cap `<= $0.15/day` borderline judge spend (zero on cached reruns), `< 350 MB` nightly batch RSS, `0 MB` web process RAM overhead.

## Pre-registered gates (ADR-035)

| Gate ID | Metric | Pass Bar | Sample / Method | Cost | Rollback / Off-switch Trigger |
|---|---|---|---|---|---|
| **G53-1 (DAG invariants)** | Acyclicity, reduction & KPK separation | `100%` edges strictly chronological (`parent_date < child_date`) & transitively reduced; `0` cross-case KPK merges; `0` daily-recap chains | Unit + `newsaggregator_test` integration (`SYS-340`) | `$0` | Raise `idf_jaccard` minimum or restrict to deterministic-high band |
| **G53-2 (Edge precision)** | Arc edge precision | `n=150` held-out candidate edges (over available span `>= 30d`; full 180d earliest **`2027-05-09`**): one-sided 95% Wilson LB `>= 0.88` (`<= 11/150` errors, `92.7%`); `0` cross-case KPK merges | Calibrated `judge_panel.py --task story_arc_edge` (`data/intel_eval/story_arc_edge_guide.md`, `>= 30` constructed anchors, `>= 10` failing cross-case KPK/daily-recap pairs, `agreement >= 0.90`, `kappa >= 0.60`, `>= 3/4` failing recall; `SYS-340`), logged in `EXPERIMENTS.md` | `~$0.15` one-time | Tighten cosine/IDF thresholds before enabling on `/entitas` |
| **G53-3 (Spend & latency)** | Daily judge cap & `/entitas` p95 | Borderline judge spend strictly `<= $0.15/day` (hard cutoff); cached pairs never re-judged; `/entitas` cold p95 `< 1,000 ms` | Integration + `scripts/check_timeline_p95.py` (`SYS-340`) | `<= $0.15/day` cap | Set borderline judge cap to `$0.00` (deterministic-high only) |

## Non-goals

- Replacing, merging with, or modifying ADR-016's 30-day newsletter story arcs (`#336`, `#340`, `#426`).
- Running unbounded LLM pairwise comparison over all 50,774 historical events.
- Generating LLM arc-summary prose across every historical arc (headline + date + outlet counts only).
- Rendering interactive `<svg>` Story Arc Swimlane DAGs on the web UI (handled by ADR-054 `SYS-341` #707).

## Consequences

- **User impact:** Investigative reporters, CorpSec teams, and policy analysts trace 6-month multi-episode sagas as clean, non-redundant chronological DAGs, and foundational turning-point moments finally receive their intended `retrospective_factor()` salience boost on `/entitas`.
- **Operational load:** Three additive Postgres tables and one nightly `< 60 s` batch script using already-installed `faiss` and `networkx`.
- **RAM / cost:** Hard cap `<= $0.15/day` borderline LLM judge (`$0` on high-confidence edges and cached reruns); `< 350 MB` nightly batch RSS; `0 MB` web RAM overhead.
- **Reversibility:** Fully additive tables; setting `retrospective_factor` input back to `0` and disabling `build_story_arc_dags.py` restores prior `/entitas` behavior cleanly.

## Alternatives rejected

- **Extend ADR-016's 30-day newsletter arc pipeline to 180 days:** Rejected because ADR-016 is tightly coupled to newsletter prose selection, fact-gate lexicons (`#426`), and blind A/B newsletter gates (`#340`), whereas corpus/entity DAGs operate purely on ADR-036 `events` and `EVENT_VEC` centroids.
- **Chain events purely by cosine similarity without anti-hub IDF-Jaccard:** Rejected because Indonesian corruption and macro stories share boilerplate vocabulary (`KPK`, `tersangka`, `dugaan korupsi`), causing unrelated cases to collapse into giant hairball mega-arcs.
- **Store raw thresholded similarity graphs without `networkx.transitive_reduction`:** Rejected because a 10-episode saga produces up to `45` dense crisscrossing edges instead of `9–12` legible causal-chain edges.

## Tickets

- `SYS-340` (#706): Nightly 180-day `story_arcs` temporal DAG builder (`transitive_reduction`) and `retrospective_factor()` activation.
- **Reused existing references:** ADR-016 & `#336`, `#340`, `#426` (distinct 30-day newsletter arcs), ADR-036 (`EVENT_VEC` & `events`), `newscrawler/core/moment_salience.py:68`.

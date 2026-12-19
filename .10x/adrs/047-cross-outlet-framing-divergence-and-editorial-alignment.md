# ADR-047: Editorial framing divergence and portal alignment blocs are computed at $0/day via within-event EVENT_VEC tangent-plane residuals and frozen .npz linear heads

**Status:** proposed (2026-12-19) · **Deciders:** owner, architect, PM · **Tracker:** TBD (Stage 2B) · **Tickets:** SYS-332 #696, SYS-333 #697 · **Related:** ADR-035, ADR-036, ADR-037, ADR-040, ADR-043

## Context

Generic article sentiment tools cannot tell the difference between bad news and hostile journalism: when a company gets fined by OJK, every portal looks "negative," hiding which outlets framed the story defensively and which pushed an investigative or alarmist angle. This ADR cancels out *what happened* by subtracting each canonical event's mean embedding from existing 1024-d `EVENT_VEC` vectors, projects the residual onto three zero-encoder `.npz` linear framing probes at `$0/day` ongoing LLM cost, and aggregates 90 days of residuals into a 38-portal Editorial Alignment Bloc Graph plus copyright-safe Two-Pole contrasting-headline cards. Think of it like removing the shared melody from a choir recording so you can hear exactly which singers are harmonizing together and which ones are pulling sharp or flat on the exact same note.

Verified baseline measurements on `newsaggregator` at `HEAD 78a2ccf` (read-only audit):
- **Existing zero-cost vector asset (`EVENT_VEC/<yyyymmdd>.npz`):** ADR-036 already computes and stores daily `1024-d` float16 unit-normalized `intfloat/multilingual-e5-large` vectors (`events` = `50,774`, `event_members` = `105,987`, `13,160` multi-outlet events in 39d).
- **Syndication-collapse requirement (`event_members.canonical_sitemap_id`):** `2,331` rows are syndicated copies. Including copies would collapse residuals toward zero and artificially fuse unrelated portals into fake alignment blocs, so framing math must strictly filter `sitemap_id = canonical_sitemap_id`.
- **Proven zero-encoder probe pattern (`newscrawler/core/importance_probe.py`):** The repo already ships `.npz` weights + JSON sidecars (`newscrawler/core/models/importance_probe.npz` & `.json`) that refuse encoder mismatches (`ProbeArtifactError`) and run `X @ W.T + b` in pure NumPy (`~0 ms`, zero PyTorch load, zero web RAM).
- **Host & budget constraints (ADR-040, ADR-037):** Single `31.37 GB` host forbids new resident ML models; SumoPod budget forbids per-article LLM framing inference (`~$3` one-time training/eval panel only); commercial cards must emit strictly headline + outlet + official link (copyright shield).

## Decision

1. **Within-event `EVENT_VEC` tangent-plane residualization & 3 frozen `.npz` linear framing heads (`SYS-332` #696).**
   - Add migration `scripts/migrate_event_framing_scores.sql` creating `event_framing_scores(event_id BIGINT, sitemap_id BIGINT, source TEXT NOT NULL, institutional_vs_critical DOUBLE PRECISION NOT NULL, hype_vs_analytical DOUBLE PRECISION NOT NULL, bullish_vs_risk DOUBLE PRECISION NOT NULL, residual_norm DOUBLE PRECISION NOT NULL, probe_version TEXT NOT NULL, scored_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY (event_id, sitemap_id))`.
   - Implement `newscrawler/core/event_framing.py`:
     - Filter strictly to canonical non-copy members (`event_members.sitemap_id = event_members.canonical_sitemap_id`) inside multi-outlet events (`>= 2` distinct canonical outlets); skip single-outlet events.
     - For each event $e$ with unit vectors $\{v_{e,o}\}$, compute the normalized centroid $\mu_e = \frac{\sum_o v_{e,o}}{\|\sum_o v_{e,o}\|_2}$ and project each outlet onto the tangent plane orthogonal to $\mu_e$:
       $$r_{e,o} = v_{e,o} - (v_{e,o} \cdot \mu_e)\,\mu_e$$
       guaranteeing $|r_{e,o} \cdot \mu_e| < 10^{-5}$ so event topic cancels out cleanly.
     - Train once (`~$3` one-time SumoPod paired labeling + `scikit-learn 1.6.1` ridge/logistic heads) and commit 3 frozen `.npz` + JSON sidecar probe artifacts (`institutional_vs_critical`, `hype_vs_analytical`, `bullish_vs_risk`) under `newscrawler/core/models/` mirroring `importance_probe.py`'s exact contract (including `ProbeArtifactError` on encoder/revision mismatch).
     - Score nightly purely in NumPy (`R @ W.T + b`) over existing `EVENT_VEC` day files: **`0` encoder loads, `$0.00/day` ongoing LLM cost, `< 10 s` nightly runtime, `< 200 MB` batch RSS**.
2. **90-day 38-portal Editorial Alignment Bloc Graph & Two-Pole card (`SYS-333` #697).**
   - Add migration `scripts/migrate_outlet_alignment_edges.sql` creating `outlet_alignment_edges(as_of DATE, source_a TEXT, source_b TEXT, shared_events INT NOT NULL, residual_cosine DOUBLE PRECISION NOT NULL, bloc_a SMALLINT NOT NULL, bloc_b SMALLINT NOT NULL, rolling_30d_ari DOUBLE PRECISION, stability_warning BOOLEAN NOT NULL DEFAULT false, PRIMARY KEY (as_of, source_a, source_b))`.
   - Nightly builder computes pairwise mean residual cosine across all portal pairs sharing `>= 10` canonical events in the trailing 90 days, partitions portals via installed `networkx 3.2.1` `greedy_modularity_communities`, and monitors stability across consecutive 30-day windows with `sklearn.metrics.adjusted_rand_score` (`stability_warning = true` whenever rolling 30d ARI `< 0.70`).
   - Add a deterministic Two-Pole contrasting-headline card builder for high-divergence events (`>= 4` distinct canonical outlets) returning strictly the two maximally opposed canonical headlines + outlet names + official URLs + framing axis delta (`0` body snippets, `0` LLM prose summaries, `0` syndicated copies).

## Pre-registered gates (ADR-035)

| Gate ID | Metric | Pass Bar | Sample / Method | Cost | Rollback / Off-switch Trigger |
|---|---|---|---|---|---|
| **G47-1 (Orthogonality)** | Tangent-plane residual math | `|r_{e,o} . mu_e| < 1e-5`; `0` syndicated copies (`sitemap_id != canonical_sitemap_id`) scored; `0` encoder loads | Deterministic unit + `newsaggregator_test` integration (`SYS-332`) | `$0` | Abort nightly framing write if residual norm or encoder sidecar check fails |
| **G47-2 (Probe accuracy)** | Directional framing agreement | One-sided 95% Wilson LB `>= 0.85` on `200` blind held-out same-event outlet pairs; nightly runtime `< 10 s` | ADR-035 two-family `judge_panel.py` (`SYS-332`), logged in `EXPERIMENTS.md` | `~$3.00` one-time train+eval | Drop any individual axis scoring LB `< 0.85`; keep passing axes only |
| **G47-3 (Bloc stability)** | 30-day editorial bloc stability | Rolling 30d Adjusted Rand Index `ARI >= 0.70`; `stability_warning = true` if `< 0.70` | Nightly `sklearn` ARI monitor (`SYS-333`) | `$0` | Suppress bloc labels on UI whenever `stability_warning = true` |
| **G47-4 (Two-Pole shield)** | Copyright & dedup safety | `0` body text snippets, `0` LLM summaries, `0` syndicated copies on `100%` of Two-Pole cards | Deterministic unit tests (`SYS-333`) | `$0` | Disable Two-Pole card rendering on assertion failure |

## Non-goals

- Running per-article LLM sentiment or framing inference in daily production (breaks `$0/day` budget).
- Loading a new transformer or fine-tuned sentiment encoder on the `31.37 GB` host (hard kill-list).
- Assigning political-party or ideological labels ("pro-government" / "opposition") to editorial blocs—blocs report empirical framing-residual clustering only.
- Publishing uncalibrated raw article sentiment scores (hard kill-list).
- Rendering interactive `<svg>` 38-portal alignment heatmaps (deferred to Phase 3) or auditing factual/number contradictions (Stage 2B).

## Consequences

- **User impact:** Analysts, IR teams, and readers instantly see *how* coverage of the exact same event diverges across Indonesian newsrooms via copyright-safe Two-Pole headline cards, and see stable 90-day editorial alignment blocs across all 38 portals.
- **Operational load:** Two additive Postgres tables, three tiny committed `.npz` + JSON sidecar files (`< 50 KB` total), and one `< 10 s` nightly NumPy/NetworkX job.
- **RAM / cost:** `~$3` one-time probe training & ADR-035 evaluation; **`$0.00/day` ongoing LLM cost**; `< 200 MB` batch RSS; `0 MB` web RAM overhead.
- **Reversibility:** Fully derived tables and frozen `.npz` artifacts; disabling the nightly scorer leaves `EVENT_VEC` and ADR-036 timelines untouched.

## Alternatives rejected

- **Prompt an LLM to rate framing on every multi-outlet article daily:** Rejected because scoring `~1,000+` articles/day would add `$10–$30/month` recurring SumoPod spend and introduce latency/drift; frozen `.npz` probes over already-computed `EVENT_VEC` vectors cost `$0/day` after one `~$3` calibration run.
- **Use raw off-the-shelf Indonesian sentiment classifiers on single articles:** Rejected because raw sentiment conflates event severity (an OJK fine is negative everywhere) with editorial framing, and loading another PyTorch model violates ADR-040's host RAM ceiling.
- **Compute portal similarity from raw `EVENT_VEC` embeddings without tangent-plane residualization:** Rejected because raw vectors cluster portals by *beat/topic overlap* (business portals vs crime portals) rather than *editorial framing* on the exact same story.
- **Include syndicated copies (`sitemap_id != canonical_sitemap_id`) in alignment edges:** Rejected because copied wire/conglomerate articles have near-identical vectors, measuring syndication overlap (already captured by ADR-043) instead of editorial framing.

## Tickets

- `SYS-332` (#696): Within-event `EVENT_VEC` tangent-plane residualization and 3 frozen `.npz` linear framing probes.
- `SYS-333` (#697): 90-day 38-portal editorial alignment bloc graph and copyright-safe Two-Pole framing card.
- **Reused existing references:** ADR-036 (`EVENT_VEC` storage & canonical `event_members`), `newscrawler/core/importance_probe.py` (`.npz` + sidecar pattern).

# ADR-047: Editorial framing divergence and portal alignment blocs are computed at $0/day via leave-one-out EVENT_VEC residuals, frozen .npz linear heads, and k>=4 null-normalized alignment

**Status:** proposed (2026-12-19) · **Deciders:** owner, architect, PM · **Tracker:** #708 · **Tickets:** SYS-332 #696, SYS-333 #697 · **Related:** ADR-035, ADR-036, ADR-037, ADR-040, ADR-043

## Context

Generic article sentiment tools cannot tell the difference between bad news and hostile journalism: when a company gets fined by OJK, every portal looks "negative," hiding which outlets framed the story defensively and which pushed an investigative or alarmist angle. This ADR cancels out *what happened* using **leave-one-out** within-event `EVENT_VEC` tangent-plane residuals (and outlet-baseline-centered linear head scores) projected onto three zero-encoder `.npz` linear framing probes at `$0/day` ongoing LLM cost, and aggregates multi-outlet events with `k >= 4` canonical outlets into a null-normalized 38-portal Editorial Alignment Bloc Graph plus copyright-safe Two-Pole contrasting-headline cards. Think of it like removing the shared melody from a choir recording so you can hear exactly which singers are harmonizing together and which ones are pulling sharp or flat on the exact same note.

Verified baseline measurements on `newsaggregator` at `HEAD 78a2ccf` / `51df3f5` (read-only audit; logged in `EXPERIMENTS.md` `2026-12-19`):
- **Existing zero-cost vector asset & history span (`EVENT_VEC/<yyyymmdd>.npz`):** ADR-036 already computes and stores daily `1024-d` float16 unit-normalized `intfloat/multilingual-e5-large` vectors across **`39` day files (`20261110..20261218`, `106,115 × 1024` fp16)** (`events` = `50,774`, `event_members` = `105,987`, `14,368` multi-outlet events). Earliest feasible rolling 30d ARI date (60d span) is **`2027-01-09`**, and earliest full 90d window is **`2027-02-08`**.
- **Mathematical proof against inclusive centroid subtraction (`EXPERIMENTS.md` `2026-12-19`):** Subtracting the inclusive centroid $\mu_e$ (including outlet $o$) forces $\sum_o r_{e,o} = 0$ (`max‖Σ_o r_o‖ = 9.0e-15`), guaranteeing pairwise residual cosine = **`-1.0000`** on all `6,986` `k=2` events (`48.6%` of multi-outlet events) and matching the exact $-1/(k-1)$ algebraic null across `k >= 3` (`-0.486`, `-0.321`, `-0.239`, `-0.144`). Leave-one-out centroids and `k >= 4` null-normalized alignment eliminate this artifact.
- **Syndication-collapse requirement (`event_members.canonical_sitemap_id`):** `2,331` rows are syndicated copies. Including copies would collapse residuals toward zero and artificially fuse unrelated portals into fake alignment blocs, so framing math must strictly filter `sitemap_id = canonical_sitemap_id`.
- **Proven zero-encoder probe pattern (`newscrawler/core/importance_probe.py`):** The repo already ships `.npz` weights + JSON sidecars (`newscrawler/core/models/importance_probe.npz` & `.json`) that refuse encoder mismatches (`ProbeArtifactError`) and run `X @ W.T + b` in pure NumPy (`~0 ms`, zero PyTorch load, zero web RAM).
- **Host & budget constraints (ADR-040, ADR-037):** Live host has `2.43 GB` web commit and `13.12 GB` free of `31.37 GB` RAM (still forbidding new resident ML models); nightly framing jobs slot cleanly inside `22:20–01:00` WIB; SumoPod budget forbids per-article LLM framing inference (`~$3` one-time training/eval panel only); commercial cards must emit strictly headline + outlet + official link (copyright shield).

## Decision

1. **Leave-one-out within-event `EVENT_VEC` residuals & 3 frozen `.npz` linear framing heads (`SYS-332` #696).**
   - Add migration `scripts/migrate_event_framing_scores.sql` creating `event_framing_scores(event_id BIGINT, sitemap_id BIGINT, source TEXT NOT NULL, institutional_vs_critical DOUBLE PRECISION NOT NULL, hype_vs_analytical DOUBLE PRECISION NOT NULL, bullish_vs_risk DOUBLE PRECISION NOT NULL, residual_norm DOUBLE PRECISION NOT NULL, probe_version TEXT NOT NULL, scored_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY (event_id, sitemap_id))`.
   - Implement `newscrawler/core/event_framing.py`:
     - Filter strictly to canonical non-copy members (`event_members.sitemap_id = event_members.canonical_sitemap_id`) inside multi-outlet events (`>= 2` distinct canonical outlets); skip single-outlet events.
     - **Leave-one-out (LOO) residualization (no inclusive centroid subtraction):** For each canonical outlet $o \in O_e$ with unit vector $v_{e,o}$, compute the leave-one-out normalized centroid $\mu_{e,-o} = \text{norm}\!\left(\frac{1}{|O_e|-1}\sum_{j \neq o} v_{e,j}\right)$ and project $v_{e,o}$ orthogonal to $\mu_{e,-o}$:
       $$r_{e,o} = v_{e,o} - (v_{e,o}^\top \mu_{e,-o})\,\mu_{e,-o}$$
       guaranteeing $|r_{e,o}^\top \mu_{e,-o}| < 10^{-5}$ while avoiding the inclusive-mean zero-sum constraint (and optionally pairing with direct scoring of the 3 frozen `.npz` linear heads on `EVENT_VEC` centered against each outlet's own rolling baseline $\bar{s}_o$).
     - Train once (`~$3` one-time SumoPod paired labeling + `scikit-learn 1.6.1` ridge/logistic heads) and commit 3 frozen `.npz` + JSON sidecar probe artifacts (`institutional_vs_critical`, `hype_vs_analytical`, `bullish_vs_risk`) under `newscrawler/core/models/` mirroring `importance_probe.py`'s exact contract (including `ProbeArtifactError` on encoder/revision mismatch).
     - Score nightly purely in NumPy (`R @ W.T + b`) inside `22:20–01:00` WIB over existing `EVENT_VEC` day files: **`0` encoder loads, `$0.00/day` ongoing LLM cost, `< 10 s` nightly runtime, `< 200 MB` batch RSS**.
2. **`k >= 4` null-normalized 38-portal Editorial Alignment Bloc Graph & Two-Pole card (`SYS-333` #697).**
   - Add migration `scripts/migrate_outlet_alignment_edges.sql` creating `outlet_alignment_edges(as_of DATE, source_a TEXT, source_b TEXT, window_days INT NOT NULL, shared_events INT NOT NULL, residual_cosine_z DOUBLE PRECISION NOT NULL, bloc_a SMALLINT NOT NULL, bloc_b SMALLINT NOT NULL, rolling_30d_ari DOUBLE PRECISION, stability_warning BOOLEAN NOT NULL DEFAULT false, PRIMARY KEY (as_of, source_a, source_b))`.
   - **Strict `k >= 4` + null-normalized alignment:** Restrict `outlet_alignment_edges` strictly to multi-outlet events with **`k >= 4` canonical independent outlets** (2-outlet and 3-outlet events are excluded from alignment edges), and null-normalize / z-score pairwise residual cosines against the $-1/(k-1)$ algebraic expectation (or correlate outlet-centered linear head scores across `k >= 4` events) across portal pairs sharing `>= 10` qualifying events.
   - **History availability & rolling ARI schedule:** Because `events`/`EVENT_VEC` start `2026-11-10`, run on the available window (`window_days >= 30`) until the full 90-day span is reached on **`2027-02-08`**. Partition portals via `networkx 3.2.1` `greedy_modularity_communities` and activate `sklearn.metrics.adjusted_rand_score` rolling 30d ARI monitoring once 60 days of history exist on **`2027-01-09`** (`rolling_30d_ari = NULL` prior to `2027-01-09`; `stability_warning = true` whenever ARI `< 0.70`).
   - Add a deterministic Two-Pole contrasting-headline card builder for high-divergence events (`>= 4` distinct canonical outlets) returning strictly the two maximally opposed canonical headlines + outlet names + official URLs + framing axis delta (`0` body snippets, `0` LLM prose summaries, `0` syndicated copies).

## Pre-registered gates (ADR-035)

| Gate ID | Metric | Pass Bar | Sample / Method | Cost | Rollback / Off-switch Trigger |
|---|---|---|---|---|---|
| **G47-1 (LOO math & non-antipodal)** | LOO orthogonality & identical-pair test | `|r_{e,o} . mu_{e,-o}| < 1e-5`; `0` syndicated copies scored; `0` encoder loads; in a synthetic 4-outlet event with 2 identically framed outlets, identical pair scores `cosine > 0` (never `-1.0`) and 2-outlet events are excluded from `outlet_alignment_edges` | Deterministic unit + `newsaggregator_test` integration (`SYS-332`, `SYS-333`) | `$0` | Abort nightly framing write if residual or encoder sidecar check fails |
| **G47-2 (Probe accuracy)** | Directional framing agreement | `n=200` blind held-out same-event outlet pairs: one-sided 95% Wilson LB `>= 0.85` (`<= 21/200` errors, `89.5%`); nightly runtime `< 10 s` | Calibrated `judge_panel.py --task framing_pair` (`data/intel_eval/framing_pair_guide.md`, `>= 30` constructed anchors, `>= 10` failing swapped/identical pairs, `agreement >= 0.90`, `kappa >= 0.60`, `>= 3/4` failing recall; `SYS-332`), logged in `EXPERIMENTS.md` | `~$3.00` one-time train+eval | Drop any individual axis scoring LB `< 0.85`; keep passing axes only |
| **G47-3 (Bloc stability)** | 30-day editorial bloc stability (`k >= 4`) | Rolling 30d Adjusted Rand Index `ARI >= 0.70` starting **`2027-01-09`** (full 90d window **`2027-02-08`**; `window_days >= 30` logged prior); `stability_warning = true` if `< 0.70` | Nightly `sklearn` ARI monitor (`SYS-333`) | `$0` | Suppress bloc labels on UI whenever `stability_warning = true` or `rolling_30d_ari IS NULL` |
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
- **Use inclusive centroid subtraction ($\mu_e$ including $o$) across all `k >= 2` events:** Rejected mathematically and empirically (`EXPERIMENTS.md` `2026-12-19`): $\sum_o r_{e,o} = 0$ forces pairwise residual cosine to `-1.0000` on every 2-outlet event (`6,986` events, `48.6%`), making alignment encode co-coverage size rather than framing. Leave-one-out centroids + `k >= 4` null-normalized alignment fix the defect.
- **Include syndicated copies (`sitemap_id != canonical_sitemap_id`) in alignment edges:** Rejected because copied wire/conglomerate articles have near-identical vectors, measuring syndication overlap (already captured by ADR-043) instead of editorial framing.

## Tickets

- `SYS-332` (#696): Within-event `EVENT_VEC` tangent-plane residualization and 3 frozen `.npz` linear framing probes.
- `SYS-333` (#697): 90-day 38-portal editorial alignment bloc graph and copyright-safe Two-Pole framing card.
- **Reused existing references:** ADR-036 (`EVENT_VEC` storage & canonical `event_members`), `newscrawler/core/importance_probe.py` (`.npz` + sidecar pattern).

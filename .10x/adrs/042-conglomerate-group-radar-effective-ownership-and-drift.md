# ADR-042: Conglomerate Group Radar computes price-free indirect ownership, separated PPR, structural gaps, and 14-day drift nightly in Postgres

**Status:** proposed (2026-12-19) · **Deciders:** owner, architect, PM · **Tracker:** #708 · **Tickets:** SYS-323 #684, SYS-324 #685, SYS-325 #686, SYS-326 #687 · **Related:** ADR-009, ADR-034, ADR-035, ADR-037, ADR-040, ADR-041, #312 (`SYS-135`), #315, #479

## Context

Indonesian listed companies rarely operate as isolated stocks: 39 KSEI conglomerate groups hold three or more listed issuers through multi-layer holding pyramids and cross-holdings, so a regulatory or legal crisis at one sister company can trigger IDX explanation requests across the group before anyone searches the sister ticker by name. This ADR establishes our flagship price-free Conglomerate Group Radar—combining a shared `WATCH` universe specification, exact Leontief effective indirect ownership, separated ownership-vs-media proximity scores, structural-vs-media gap diffs, and 14-day new-bridge drift—served from precomputed Postgres tables in under 200 ms. Think of it like an electrical breaker map paired with a thermal camera for a large office complex: KSEI tells you which rooms share the same circuit breaker even behind walls, while media drift shows where heat is suddenly jumping onto a new wire.

Verified baseline measurements on `newsaggregator` at `HEAD 78a2ccf` / `51df3f5` (read-only audit, `transaction_read_only = on`; logged in `EXPERIMENTS.md` `2026-12-19`):
- **Target wedge:** `39` KSEI conglomerate groups with `>= 3` listed IDX members (`listed_companies` = `944`, `entity_relations` = `6,863` rows, `as_of = 2026-10-30`).
- **Leontief indirect ownership ($W_{\text{eff}} = W(I-W)^{-1}$):** Non-custodian KSEI matrix is `5,641 × 5,641` with `6,239` directed edges. Spectral radius `rho(W) = 0.036948 < 1`; Neumann series converged in `13` iterations (`0.02 s`, `55 MB` RSS) to residual `1.2e-16`, uncovering `681` off-diagonal indirect stakes `> 1%` into IDX tickers—including **`Danantara AM → BRIS = 48.54%` indirect (`0.00%` direct)** summed across `BMRI` (`26.65%`) + `BBNI` (`13.84%`) + `BBRI` (`8.05%`), `MALACCA TRUST → MTWI 77.19%`, `PT Multi Artha Pratama → CBDK 73.09%`, and `EMTK → RSGK 65.58%`. Louvain modularity reached `Q = 0.8653` (IDX) / `0.6506` (Top-2k). All `3` non-custodian cross-holding cycles (`{KPIG, BCAP, BMTR}` `rho=0.0351`, `{VICO, BMSR}` `rho=0.0369`) stayed intact with `< 0.01 pp` off-diagonal distortion.
- **PPR risk-proximity audit (`alpha = 0.85`, 13 seeds):** Raw blended PPR scored `9/20` high-signal vs `10/20` noise (`1/20` medium). Structural hits were invisible to keyword search (`SWID` with `0` news mentions via `PT. SARASWANTI UTAMA → SAMF`; `LAND` with `1` mention via `PT. GRAHA MULIA INDOTAMA → HOMI`; `DUTI → BSDE → SMDM`), while noise came from 3 exact causes: MSCI mega-cap co-mention bleed (`6/20`), undamped star-hubs `BEI`/`OJK`/`ATR/BPN` (`4/20`), and homonym seed `TIFA`.
- **14-day structural drift (`2026-12-05..12-18` vs prior 76d `2026-09-20..12-04`):** Completed in `11.11 s`, finding `12,530` brand-new clean bridges (`>= 3` articles, `>= 2` outlets in 14d; `0` in prior 76d), including `30` `IDX ↔ Regulator` (`UNSP/ELTY ↔ KPK`, `ACES ↔ BEI`, `PTPP ↔ Ditjen Migas`) and `7` `IDX ↔ IDX` (`LUCY ↔ POLL` OJK sanction, `SMRA ↔ UNSP/ELTY` KPK summons spreading to Bakrie).
- **Binding ADR-009 & ADR-037 constraints:** G1 stock-return contagion backtest failed (`#479`: `12,596` triggers, ratio `0.979x`, `p = 0.9927`, direction `0.499`), and ADR-037 D1 forbids price display or Yahoo EOD redistribution. Conglomerate Group Radar therefore sells **visibility and structural exposure**, never stock alpha or prices.

## Decision

1. **Shared `WATCH` specification & deterministic universe expander (`SYS-323` #684).**
   - Add migration `scripts/migrate_watch_specs.sql` creating `watch_specs(watch_id BIGSERIAL PRIMARY KEY, slug TEXT UNIQUE NOT NULL, name TEXT NOT NULL, mode TEXT NOT NULL, seed_entity_ids BIGINT[] NOT NULL, expansion_rule TEXT NOT NULL, facets JSONB NOT NULL DEFAULT '{}', delivery_channel TEXT NOT NULL DEFAULT 'web', updated_at TIMESTAMPTZ NOT NULL DEFAULT now())` (reserving `watch_id = 0` as the sentinel for global non-watch signals in ADR-045).
   - Implement `newscrawler/core/watch_expander.py` supporting five deterministic expansion rules reused by all 5 modes: `none`, `ksei_20pct` (non-custodian KSEI `>= 20%`), `w_eff_5pct` (Leontief `W_eff >= 0.05`), `controllers` (top non-custodian controlling chain), and `top_k_comention` (filtered via `clean_graph.py` `CLEAN_ENTITY_TYPES = ('PERSON', 'ORGANIZATION')`, `SYS-320` #680). Every expanded entity returns explicit provenance (`seed`, `ksei_direct`, `w_eff`, `controller`, `comention`).
2. **Nightly Leontief $W_{\text{eff}}$, 4-cycle detector, and separated PPR (`SYS-324` #685).**
   - Add migration `scripts/migrate_conglomerate_graph.sql` creating:
     - `entity_effective_ownership(as_of DATE, holder_entity_id BIGINT, target_entity_id BIGINT, direct_pct DOUBLE PRECISION, effective_pct DOUBLE PRECISION, hop_count SMALLINT, top_paths JSONB, is_cycle_member BOOLEAN, PRIMARY KEY (as_of, holder_entity_id, target_entity_id))`;
     - `entity_blast_ppr(as_of DATE, seed_entity_id BIGINT, neighbor_entity_id BIGINT, ppr_ksei DOUBLE PRECISION, ppr_comention_damped DOUBLE PRECISION, rank_ksei SMALLINT, rank_comention SMALLINT, PRIMARY KEY (as_of, seed_entity_id, neighbor_entity_id))`.
   - Implement nightly solver `scripts/build_conglomerate_graph.py` using installed `scipy 1.13.1` (`scipy.sparse` Neumann series $W_{\text{eff}} = \sum_{k=1}^{K} W^k$ until $\|W_{\text{eff}} - W - W_{\text{eff}} W\|_\infty < 10^{-12}$, verifying `rho(W) < 1`) and `networkx 3.2.1` (`simple_cycles(length_bound=4)`) to flag cross-holding loops.
   - **Never compute raw blended PPR.** Compute `ppr_ksei` strictly over non-custodian KSEI ownership edges (`alpha = 0.85`, zero co-mention bleed) and `ppr_comention_damped` separately over `SYS-320`-cleaned co-mentions (`CLEAN_ENTITY_TYPES = ('PERSON', 'ORGANIZATION')`) with inverse-degree hub damping ($w_{uv} / \sqrt{d_u d_v}$).
3. **Nightly structural-vs-media gap diff & 14-day drift engine (`SYS-325` #686).**
   - Add migration `scripts/migrate_structural_drift.sql` creating:
     - `entity_structural_gaps(as_of DATE, entity_a BIGINT, entity_b BIGINT, gap_kind TEXT CHECK (gap_kind IN ('ksei_blind_spot','emergent_clique')), weight DOUBLE PRECISION, evidence_count INT, PRIMARY KEY (as_of, entity_a, entity_b, gap_kind))` computing $E_{\text{KSEI}} \triangle E_{\text{media}}$ (`ksei_blind_spot` = KSEI sibling `>= 20%` or `W_eff >= 5%` with `0` media co-mentions in 90d; `emergent_clique` = filtered media pair `>= 3` articles, `>= 2` outlets, `NPMI >= 0.2` absent from KSEI);
     - `entity_drift_bridges(as_of DATE, entity_a BIGINT, entity_b BIGINT, pair_class TEXT, articles_14d INT, outlets_14d INT, sample_sitemap_ids BIGINT[], PRIMARY KEY (as_of, entity_a, entity_b))` emitting only `SYS-320`-clean pairs with `>= 3` articles and `>= 2` outlets in the trailing 14d and `0` co-mentions in the prior 76d.
4. **Price-free Conglomerate Group Radar web views (`SYS-326` #687).**
   - Add `GET /grup` (39 KSEI conglomerate groups index and group radar page) and extend `GET /entitas/{id}` with indirect-ownership `W_eff`, 4-cycle badge, blind-spot/emergent-clique gap, and 14-day drift cards.
   - Every handler executes `SET LOCAL jit = off` (ADR-040 Decision 6), reads strictly precomputed Postgres tables, imports `0` ML models, and renders `0` stock prices or returns.
   - **Resource & cost budget:** `$0.00/day` LLM spend; `< 350 MB` peak nightly batch RSS; `0 MB` additional web RAM (`2.43 GB` live web commit, `13.12 GB` free of `31.37 GB` RAM); nightly runtime `< 60 s` combined (`W_eff` + separated PPR + gaps + drift), scheduled sequentially inside `22:20–01:00` WIB after the `21:00→22:16` extraction/comentions/timeline pipeline.

## Pre-registered gates (ADR-035)

| Gate ID | Metric | Pass Bar | Sample / Method | Cost | Rollback / Off-switch Trigger |
|---|---|---|---|---|---|
| **G42-1 (`WATCH`)** | Determinism & speed | `100%` byte-identical expansion across shuffled inputs; `< 50 ms` for 50-entity group; `0` custodians | Unit + `newsaggregator_test` integration (`SYS-323`) | `$0` | Disable expansion rule flag; fall back to `none` |
| **G42-2 (Leontief)** | Numerical accuracy & cycles | `rho(W) < 1`; Neumann residual `< 1e-12`; `100%` length-`<=4` cycles flagged; runtime `< 30 s`, RSS `< 350 MB` | Unit + read-only `live:` dry run (`SYS-324`) | `$0` | Keep previous `as_of` snapshot; abort write if `rho(W) >= 1` |
| **G42-3 (Separated PPR)** | Zero star-hub leakage | `0` star-hub (`BEI`/`OJK`/`ATR/BPN`) or co-mention bleed into `ppr_ksei` top-10 | Unit + `live:` dry run (`SYS-324`) | `$0` | Hide `ppr_comention_damped` card if noise recurs; keep `ppr_ksei` |
| **G42-4 (Drift hygiene)** | Clean-bridge purity | `0` `LOCATION`, credited-source, initials-only, or 9-collision-ticker bridges; runtime `< 30 s` | Unit + read-only `live:` dry run (`SYS-325`) | `$0` | Gate drift cards on `SYS-320` filter pass |
| **G42-5 (Web latency)** | Cold p95 & price-free shield | `GET /grup` & `/entitas/{id}` cold p95 `< 200 ms`; `check_timeline_p95.py < 1,000 ms`; `0` prices/ML imports | `live: scripts/check_grup_p95.py --runs 20` (`SYS-326`) | `$0` | Feature-flag `/grup` route off without touching `/entitas` |

## Non-goals

- Displaying stock prices, price charts, or Yahoo EOD returns (ADR-037 D1; hard kill-list).
- Making predictive stock-alpha or return-contagion claims (G1 failed at `0.979x, p = 0.9927`, `#479`).
- Deploying Neo4j or any external graph database (ADR-009 rejected; `5,641`-node sparse matrix solves in `0.06 s`).
- Rendering interactive `<svg>` ownership pyramids (deferred to Phase 3).
- Public unauthenticated multi-tenant SaaS signup or payment checkout.

## Consequences

- **User impact:** CorpSec and IR teams across the 39 KSEI conglomerate groups gain an immediate, price-free radar exposing hidden indirect parent stakes (`Danantara → BRIS 48.54%`), zero-mention exposed siblings (`SWID`), and brand-new regulatory/peer bridges (`UNSP/ELTY ↔ KPK`, `LUCY ↔ POLL`) within 200 ms.
- **Operational load:** Four additive Postgres migrations and two nightly `< 30 s` Python scripts scheduled sequentially inside `22:20–01:00` WIB (after `21:00→22:16` extraction/comentions, before `01:30` upkeep); zero new daemons or containers.
- **RAM / cost:** `$0.00/day` LLM cost, `< 350 MB` transient nightly batch RSS, `0 MB` web process RAM increase (`2.43 GB` live web commit, `13.12 GB` free of `31.37 GB` host RAM).
- **Reversibility:** Fully additive tables and read-only web routes; rolling back requires only disabling the nightly scripts and `/grup` route.

## Alternatives rejected

- **Neo4j graph database:** Rejected per ADR-009—adds a second operational store outside Postgres backups and `.scheduled_crawl.lock`, whereas `scipy.sparse` solves the entire `5,641`-node KSEI Leontief system in `0.06 s`.
- **Raw blended KSEI + co-mention PPR:** Rejected empirically after W1's live audit (`78a2ccf`) showed `10/20` noise from MSCI co-mention bleed (`6/20`) and undamped star-hubs `BEI`/`OJK`/`ATR/BPN` (`4/20`).
- **Predictive ownership-graph stock alpha product:** Rejected empirically by ADR-009 G1 (`#479`: `12,596` triggers, `0.979x` vs baseline, `p = 0.9927`).
- **On-request graph traversal inside FastAPI:** Rejected because `/entitas` sits near its `1,000 ms` cold-buffer ceiling (`908 ms`, `SYS-262`); precomputing nightly guarantees `< 200 ms` reads with `SET LOCAL jit = off`.

## Tickets

- `SYS-323` (#684): Shared `WATCH` specification table and deterministic entity-universe expander.
- `SYS-324` (#685): Nightly Leontief indirect ownership (`W_eff`), 4-cycle detector, and separated KSEI vs hub-damped PPR.
- `SYS-325` (#686): Nightly structural-vs-media gap detector and 14-day structural drift engine.
- `SYS-326` (#687): Price-free Conglomerate Group Radar web views (`/grup` and `/entitas/{id}` cards).
- **Reused existing issues:** `#312` (`SYS-135`, group-only `Terkait` line), `#315` (entity pages tracker), `#479` (G1 null backtest record).

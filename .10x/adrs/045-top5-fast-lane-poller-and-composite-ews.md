# ADR-045: Top-5 originator fast-lane polling feeds a $0/day Composite Early-Warning Score and copyright-safe Telegram flash cards

**Status:** proposed (2026-12-19) · **Deciders:** owner, architect, PM · **Tracker:** #708 · **Tickets:** OPS-86 #691, SYS-330 #692 · **Related:** ADR-035, ADR-037, ADR-039, ADR-040, ADR-042, ADR-043, #548 (`DBT-87`), #584, #603, #613 (`SYS-299`)

## Context

Our main twice-daily corpus crawl runs at 03:00 and 19:00 WIB, leaving a 4.9 to 9.3-hour blind window during market and crisis hours, while our existing rising-entity ranker (ADR-039) measures 7-day volume rather than intraday shocks. This ADR pairs a lightweight, isolated ADR-037 fast-lane poller over Indonesia's top 5 empirically verified news originators with a `$0/day` Composite Early-Warning Score (`EWS`) that fuses semantic novelty, conglomerate blast radius, and independent-media-group velocity into copyright-safe Telegram flash alerts. Think of it like placing five smoke detectors right above the kitchen stove instead of checking the whole building's electric meter twice a day: you catch a real fire in minutes without triggering alarms every time someone boils water.

Verified baseline measurements on `newsaggregator` at `HEAD 78a2ccf` / `51df3f5` (read-only audit; logged in `EXPERIMENTS.md` `2026-12-19`):
- **Twice-daily crawl latency:** `4.9–9.3 h` median publication-to-crawl lag (`KONTAN` `4.9 h`, `WARTAEKONOMI` `18.0 h`, `KATADATA` `24.7 h`), and ADR-037 E2 failed across the original 8-portal set (`53.50%` volume meeting p90 `<= 30 min`, `#584`/`SYS-276`, because `INVESTORID`/`EMITENNEWS` lacked timestamps and `WARTAEKONOMI` lagged `1,170 min`).
- **Empirically verified top 5 originators (W2 cascade audit, `13,160` multi-outlet events):**
  - `KONTAN` (`46.6%` corporate first-mover, `54.4%` market/commodity), `DETIK` (`52.2%` legal/crime, `41.7%` policy, `39.4%` corporate), `ANTARANEWS` (`43.3%` policy, `51.6%` legal, wire backbone), `CNBC` (`36.3%` policy, `33.5%` corporate), and `BLOOMBERGTECHNOZ` (`51.9%` market/commodity, `ev=44543` BI Rate `+0m`).
- **Viral cascade cadence (`>= 3` timestamped outlets, `169.4/day`):** `< 30 min`: `10.2/day` (max `48`), `< 60 min`: `21.9/day` (max `72`), `< 180 min`: `57.0/day` (max `129`).
- **Existing assets, schedule & host limits:** Qdrant `news_l1` already holds `389,493` unit-normalized `384-d` lead vectors (ADR-040); live host has `2.43 GB` web commit and `13.12 GB` free of `31.37 GB` RAM (forbidding any new resident ML models). Verified daily schedule (WIB): `01:30` upkeep, `03:00` crawl (`→04:01`), `05:00` backup, `06:00` newsletter (`→06:10`), `19:00` crawl (`→20:22`), `21:00` extraction/comentions/timeline (`→22:16`). ADR-037 mandates zero corpus writes from the fast lane, zero prices, and headline + outlet + link only on commercial Telegram surfaces.

## Decision

1. **Unified top-5 originator fast-lane poller (`OPS-86` #691 — implements and supersedes ADR-037's unbuilt fast lane).**
   - This poller and its staging tables (`fast_lane_items`, `fast_lane_stories`) **implement and supersede ADR-037's unbuilt 8-portal fast-lane poller as ONE unified fast lane** (never running a second duplicate poller on `KONTAN`/`CNBC`).
   - Build `scripts/run_fast_lane_poller.py` polling strictly the 5 empirically verified originators (`KONTAN`, `DETIK`, `ANTARANEWS`, `CNBC`, `BLOOMBERGTECHNOZ`) through their verified sitemaps/RSS feeds on ADR-037's WIB schedule (`06:30–20:00 WIB`: `5 min` cadence `07:00–17:30 WIB`, `15 min` outside).
   - **Strict ADR-037 isolation:** Writes exclusively to dedicated fast-lane staging tables (`fast_lane_items`, `fast_lane_stories`), NEVER touches `sitemaps`, `articles`, `chunks`, or Qdrant, acquires no `.scheduled_crawl.lock`, imports `0` PyTorch/SentenceTransformer/FAISS modules, runs on the repo's Python 3.9 venv until `DBT-87` (#548), honors `429 Retry-After` backoff, and stays `< 200 MB` peak RSS.
2. **Nightly 8-medoid semantic baselines & `$0/day` Composite `EWS` (`SYS-330` #692).**
   - Add migration `scripts/migrate_early_warning_signals.sql` creating:
     - `entity_semantic_baselines(entity_id BIGINT, as_of DATE, medoid_idx SMALLINT, vector_fp16 BYTEA, sample_count INT, PRIMARY KEY (entity_id, as_of, medoid_idx))` storing up to `8` unit-normalized `news_l1` medoids per active entity built nightly in `22:20–01:00` WIB from Qdrant (`scikit-learn 1.6.1`, `< 200 MB` RSS, `$0` LLM);
     - `early_warning_signals(signal_id BIGSERIAL PRIMARY KEY, watch_id BIGINT NOT NULL DEFAULT 0, story_key TEXT NOT NULL, entity_id BIGINT NOT NULL, novelty_z DOUBLE PRECISION, blast_score DOUBLE PRECISION, velocity_groups INT, ews_score DOUBLE PRECISION NOT NULL, tier TEXT NOT NULL CHECK (tier IN ('WATCH','ELEVATED','CRITICAL')), first_seen_at TIMESTAMPTZ NOT NULL, emitted_at TIMESTAMPTZ, UNIQUE (watch_id, story_key))` — using sentinel `watch_id = 0` for global non-watch signals so `ON CONFLICT (watch_id, story_key)` is 100% idempotent on PostgreSQL 12.2 (where `NULL`s are distinct in `UNIQUE` constraints).
   - Compute the Composite Early-Warning Score using three bounded normal-CDF components:
     $$\text{EWS} = 100 \cdot \left(\Phi(\text{Novelty}) \cdot \Phi(\text{KSEI / Damped-PPR Blast}) \cdot \Phi(\text{Indep.-Group Velocity})\right)^{1/3}$$
     where **Novelty** is `1 - max_cosine` against the entity's 8-medoid baseline (standardized per entity), **Blast** combines ADR-042's `ppr_ksei` / `W_eff` exposure and `ppr_comention_damped`, and **Indep.-Group Velocity** counts **distinct media conglomerates** (ADR-043 `media_groups.json`) within `60 min` so MNC/CT Corp mirrors never inflate velocity.
   - Calibrate deterministic tier thresholds (`WATCH`, `ELEVATED`, `CRITICAL`) targeting `1–5` median alerts per watched conglomerate per day, deduplicated per story (reusing ADR-037 E4 B' `#613` rules on fast-lane items).
3. **Copyright-safe Telegram flash card:** Every alert renders strictly `[TIER]` + headline + outlet (+ `[Paywall]` tag if gated) + WIB timestamp + official URL + watched entity/group provenance (`0` LLM prose summaries, `0` stock prices, capped at top 5 outlets + `"+N sumber lainnya"` well below Telegram's `4,096`-char limit).
   - **Resource & cost budget:** `$0.00/day` ongoing LLM cost (`~$0.15` one-time ADR-035 `EWS` Precision@Top-3 panel eval), `< 200 MB` RSS for the fast-lane poller, `0` resident ML encoders added.

## Pre-registered gates (ADR-035)

| Gate ID | Metric | Pass Bar | Sample / Method | Cost | Rollback / Off-switch Trigger |
|---|---|---|---|---|---|
| **G45-1 (Poller isolation)** | Zero corpus/lock/ML overlap | `0` writes to `sitemaps`/`articles`/`chunks`/Qdrant; `0` PyTorch/FAISS imports; RSS `< 200 MB` | Unit + process import/RSS audit (`OPS-86`) | `$0` | Kill poller service; corpus crawl is 100% unaffected |
| **G45-2 (Fast-lane lag)** | Listing lag & block rate | Aggregate `first_seen_at - published_at` p90 `<= 30 min`; `0` HTTP `403`/`429` blocks; `0` crawl-lock collisions | 24h `live: scripts/check_fast_lane_lag.py --hours 24` (`OPS-86`) | `$0` | Remove lagging/403 portal from fast-lane config immediately |
| **G45-3 (EWS precision)** | Precision@Top-3 & alert volume | `n=150` alerts over 60d replay: one-sided 95% Wilson LB `>= 0.85` (`<= 15/150` errors, `90.0%` precision, exact one-sided 95% Wilson LB `0.8524 >= 0.85`; `16/150` = `0.8447 < 0.85`); median `1–5` alerts/watchlist/day | Calibrated `judge_panel.py --task ews_alert` (`data/intel_eval/ews_alert_guide.md`, `>= 30` constructed anchors, `>= 10` failing recurring-recap/mirror/low-novelty alerts, `agreement >= 0.90`, `kappa >= 0.60`, `>= 3/4` failing recall; `SYS-330`), logged in `EXPERIMENTS.md` | `~$0.15` one-time | Raise `ELEVATED`/`CRITICAL` cutoffs or switch Telegram channel to shadow log |
| **G45-4 (Copyright shield)** | Alert card compliance | `0` LLM prose summaries, `0` prices, `< 4,096` chars on `100%` of rendered cards | Deterministic unit suite (`SYS-330`) | `$0` | Halt Telegram dispatch on formatter assertion failure |

## Non-goals

- Running the full 36-portal corpus crawl hourly (model loads take `~2 min/source × 27 sources` and collide with `.scheduled_crawl.lock`, rejected in ADR-037).
- Building paid Telegram Stars or Mayar checkout flows (handled under ADR-037 commercialization, not this EWS ADR).
- Replacing ADR-039's 7-day `/entitas` rising-entity rail.
- Provisioning a remote Phase-2 VPS before local fast-lane lag and EWS precision gates pass.
- Ingesting primary IDX Keterbukaan Informasi disclosures (covered by ADR-046).

## Consequences

- **User impact:** Watched conglomerate groups receive intraday flash alerts within `<= 30 min` of publication on the 5 fastest Indonesian newsrooms without suffering alert fatigue from single-conglomerate mirrors or routine recurring coverage.
- **Operational load:** One lightweight `< 200 MB` scheduled poller process (`06:30–20:00 WIB`), one additive migration, and one nightly 8-medoid baseline job.
- **RAM / cost:** `$0.00/day` LLM cost; `< 200 MB` poller RSS (fits comfortably inside ADR-040's `31.37 GB` host budget without displacing Postgres or Qdrant).
- **Reversibility:** Fully isolated staging tables and fast-lane process; stopping the poller and Telegram sender leaves the main pipeline completely untouched.

## Alternatives rejected

- **Poll all 38 portals every 5 minutes:** Rejected because 33 portals rarely break stories first and add block risk + CPU/bandwidth churn; the top 5 empirically verified originators capture the majority of breaking corporate, policy, and legal scoops while keeping request volume `< 1%` of the corpus crawl.
- **Alert on raw mention-volume spikes (ADR-039 style) without novelty or media-group dedup:** Rejected because MNC (`INEWS ↔ SINDONEWS → IDXCHANNEL`) mirror bursts and recurring daily price recaps (ANTM gold articles in `#608`) flood users with false crises.
- **Score incoming fast-lane stories with an LLM urgency classifier:** Rejected because per-item LLM polling breaks the `$0/day` budget and introduces provider-outage latency; geometric-mean `EWS` over precomputed 8-medoid `news_l1` baselines + KSEI blast + independent-group velocity runs in milliseconds locally.

## Tickets

- `OPS-86` (#691): Lightweight top-5 originator fast-lane sitemap/RSS poller (ADR-037 isolated lane).
- `SYS-330` (#692): Composite Early-Warning Score (`EWS`) engine with 8-medoid novelty baselines and Telegram flash card.
- **Reused existing references:** ADR-037, `#548` (`DBT-87`, Python 3.12 migration), `#584` / `#603` (freshness), `#613` (`SYS-299`, E4 B' frozen story merge).

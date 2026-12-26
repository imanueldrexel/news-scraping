# ADR-048: Outward numeric-conflict alignment and off-peak NLI subprocess auditing detect cross-portal contradictions at $0/day LLM cost

**Status:** rejected (2026-12-20 — empirical gate G48-2: 2/110 = 1.82%, Wilson LB 0.0060; #698 closed not planned) · **Deciders:** owner, architect, PM · **Tracker:** #708 · **Tickets:** SYS-334 #698 (closed `not planned`) · **Related:** ADR-024, ADR-035, ADR-036, ADR-037, ADR-040, ADR-047, #429 (`SYS-199`), #430 (`SYS-200`)

> **2026-12-20 Empirical Gate Outcome (`G48-2`, `EXPERIMENTS.md`):** Decisively rejected on blind held-out live evaluation (`110/150` judged before account-wide SumoPod HTTP 422 `117.3/117.3`): overall precision **`2/110` (`1.82%`, Wilson `LB = 0.0060 < 0.85`, max mathematically possible `42/150 = 28.0%`)** — `numeric_conflict` `2/71` (`2.82%`, `LB = 0.0094`, comparing distinct sub-items/scopes/entities/benchmarks within broad events) and `claim_denial` `0/39` (`0.00%`, `LB = 0.0000`, `mDeBERTa` NLI firing on non-contradicting angles/quotes). Per owner decision (`Item 75 e1617`), dead auditor code was dropped without merging to `dev` and `SYS-334` (`#698`) was closed `not planned`. See `EXPERIMENTS.md` (`2026-12-20 — SYS-334`).

## Context

When five Indonesian portals cover the same corporate deal, regulatory fine, or enforcement event, they frequently publish conflicting figures (for example, `Rp 1,2 triliun` on one outlet vs `Rp 1,8 triliun` on another) or follow an initial claim with an official denial (`bantah`, `klarifikasi`, `tidak benar`). Today our repo already ships numeric/date extractors (`event_card.py:96-115`) and a local NLI scorer (`nli_check.py:86`, `HfScorer`), yet both point strictly *inward* to check our own newsletter summaries rather than *outward* across portals covering the same canonical event. Think of it like owning a bank-grade counterfeit bill detector and only using it to check your own lunch receipt instead of scanning the bills coming across the counter: the instrument is already paid for and calibrated on your desk—you just turn it outward toward the newsrooms.

Verified baseline measurements on `newsaggregator` at `HEAD 78a2ccf` / `51df3f5` (read-only audit; logged in `EXPERIMENTS.md` `2026-12-19`):
- **Canonical multi-outlet event substrate:** `events` = `50,774`, `event_members` = `105,987`, `13,160` timestamped multi-outlet events over `39` days (`2,331` syndicated copies marked via `event_members.canonical_sitemap_id` that must be excluded so copied typos never look like independent confirmation).
- **Existing sentence-level vectors & NLI tooling:** Qdrant `news_l2` already stores `2,792,178` unit-normalized `384-d` paragraph/sentence embeddings (`chunks` = `3,179,313`), `event_card.numbers()`/`dates()` already normalize Indonesian rupiah/trillion/percent/date tokens, and `nli_check.HfScorer` + `nli_shadow` (`765` rows; `#429` `SYS-199`, `#430` `SYS-200`) already prove local NLI inference works without calling a paid LLM.
- **Host RAM & schedule reality (ADR-040, `EXPERIMENTS.md` `2026-12-19`):** The live host has `2.43 GB` web commit and `13.12 GB` free of `31.37 GB` RAM, yet still forbids loading `HfScorer` persistently inside `newscrawler/web`. Verified daily schedule (WIB): `01:30` upkeep (`3m`), `03:00` crawl (`→04:01`), `05:00` backup, `06:00` newsletter (`→06:10`), `19:00` crawl (`→20:22`), `21:00` extraction/comentions/timeline (`→22:16`). Any NLI model load must run strictly as a bounded, short-lived off-peak batch subprocess inside **`22:20–01:00` WIB** that exits cleanly and releases all memory before `01:30` upkeep and `03:00` crawl.

## Decision

1. **Additive contradiction table (`scripts/migrate_event_contradictions.sql`, `SYS-334` #698).**
   - Create `event_contradictions(contradiction_id BIGSERIAL PRIMARY KEY, event_id BIGINT NOT NULL REFERENCES events(event_id), kind TEXT NOT NULL CHECK (kind IN ('numeric_conflict','claim_denial')), sitemap_a BIGINT NOT NULL, sitemap_b BIGINT NOT NULL, source_a TEXT NOT NULL, source_b TEXT NOT NULL, claim_a_excerpt TEXT NOT NULL, claim_b_excerpt TEXT NOT NULL, value_a DOUBLE PRECISION, value_b DOUBLE PRECISION, unit TEXT NOT NULL DEFAULT '', metric_noun TEXT NOT NULL DEFAULT '', nli_p_contradict DOUBLE PRECISION, cosine_sim DOUBLE PRECISION, detected_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE (event_id, kind, sitemap_a, sitemap_b, unit, metric_noun))`. Using `NOT NULL DEFAULT ''` on `unit` and `metric_noun` ensures `ON CONFLICT` is 100% idempotent on PostgreSQL 12.2 (where `NULL` values are treated as distinct in `UNIQUE` constraints, preventing duplicate `claim_denial` rows on reruns).
   - **Commercial copyright rule:** `claim_a_excerpt` and `claim_b_excerpt` are internal audit fields and **MUST NEVER be rendered on commercial surfaces** (commercial views and alerts emit headline + outlet + official link only, per ADR-037).
   - Never adjudicate which outlet is "true": store strictly the conflicting pair, normalized numeric values or denial cue, and links back to both canonical articles.
2. **Stage A — Deterministic outward numeric-conflict aligner (`scripts/audit_event_contradictions.py`).**
   - Filter strictly to canonical non-copy articles (`event_members.sitemap_id = event_members.canonical_sitemap_id`) inside multi-outlet events (`>= 2` distinct canonical outlets).
   - Align candidate sentence/chunk pairs across distinct portals using existing Qdrant `news_l2` vectors with cosine `>= 0.75`.
   - Extract normalized numbers and units via `event_card.numbers()`/`dates()`, requiring **both a shared unit** (`Rp`, `%`, `USD`, `saham`, `orang`, etc.) **and a shared metric noun** (`laba`, `denda`, `nilai transaksi`, `target`, `dividen`) before comparing magnitudes.
   - **`update_progression` guard:** Suppress monotonic rising time-series counts published chronologically later on disaster/casualty/evacuee/vote-tally topics (`korban`, `tewas`, `luka`, `pengungsi`, `suara masuk`) so normal breaking-news updates never fire false contradiction alerts.
3. **Stage B — Budgeted off-peak `nli_check.HfScorer` denial/contradiction subprocess.**
   - Pre-filter candidate cross-portal sentence pairs to those containing explicit Indonesian denial/rebuttal cues (`bantah`, `membantah`, `klarifikasi`, `hoaks`, `tidak benar`, `keliru`, `menepis`) paired with an aligned claim chunk (`news_l2` cosine `>= 0.75`) from another portal in the same `event_id`.
   - Spawn `nli_check.HfScorer` in an isolated off-peak subprocess capped at `<= 120 s` wall clock per nightly run (bounded candidate queue, running outside crawl hours and never holding `.scheduled_crawl.lock`), persisting only pairs with `p_contradict >= 0.80`.
   - **Resource & cost budget:** **`$0.00/day` ongoing LLM cost** (`~$0.10` one-time ADR-035 blind panel eval), **`0 MB` web process RAM**, transient off-peak subprocess `<= 120 s`.

## Pre-registered gates (ADR-035)

| Gate ID | Metric | Pass Bar | Sample / Method | Cost | Rollback / Off-switch Trigger |
|---|---|---|---|---|---|
| **G48-1 (Numeric align & copyright)** | Alignment, progression & excerpt guard | `0` cross-unit mismatches; `100%` monotonic rising casualty/disaster counts suppressed as `update_progression`; `0` syndicated copies audited; `0` duplicate `claim_denial` rows on rerun (`NOT NULL DEFAULT ''`); `claim_a_excerpt`/`claim_b_excerpt` never rendered on commercial surfaces | Deterministic unit + PG 12.2 integration tests (`SYS-334`) | `$0` | Disable numeric-conflict writer if unit-guard or copyright assertion fails |
| **G48-2 (Precision)** | Flagged contradiction precision | `n=150` blind held-out flagged pairs (`numeric_conflict` + `claim_denial` at `p_contradict >= 0.80`): one-sided 95% Wilson LB `>= 0.85` (`<= 15/150` errors, `90.0%` precision, exact one-sided 95% Wilson LB `0.8524 >= 0.85`; `16/150` = `0.8447 < 0.85`) | Calibrated `judge_panel.py --task contradiction_pair` (`data/intel_eval/contradiction_pair_guide.md`, `>= 30` constructed anchors, `>= 10` failing `update_progression`/cross-unit/identical pairs, `agreement >= 0.90`, `kappa >= 0.60`, `>= 3/4` failing recall; `SYS-334`), logged in `EXPERIMENTS.md` | `~$0.10` one-time | Raise `p_contradict` cutoff (`0.80 -> 0.88`) or hide `claim_denial` while keeping `numeric_conflict` |
| **G48-3 (Host safety)** | Subprocess wall time & web RAM | Off-peak NLI subprocess `<= 120 s` in `22:20–01:00` WIB; `0` `HfScorer`/PyTorch imports in `newscrawler/web`; `$0/day` LLM calls | Integration + import/timing check (`SYS-334`) | `$0` | Abort subprocess via hard `120 s` timeout; keep numeric-only mode (`0` ML) |

## Non-goals

- Loading `HfScorer` or any NLI model persistently inside FastAPI (`newscrawler/web`) or the fast-lane poller.
- Replacing or modifying inward newsletter NLI verification (`#429` `SYS-199`, `#430` `SYS-200`).
- Declaring one portal "fact-checked true" or "fake news"—this auditor flags *divergence between published sources* for human/IR verification only.
- Auditing single-outlet events or syndicated copies (`sitemap_id != canonical_sitemap_id`).
- Running per-event LLM contradiction detection across the corpus.

## Consequences

- **User impact:** IR, compliance, and investigative teams immediately catch misquoted transaction values (`Rp 1.2T` vs `Rp 1.8T`) and official denials across portals inside the same canonical event without reading 15 duplicate articles.
- **Operational load:** One additive Postgres table (`event_contradictions`) and one bounded nightly off-peak job (`<= 120 s` NLI cap).
- **RAM / cost:** `$0.00/day` ongoing LLM cost (`~$0.10` one-time ADR-035 eval); `0 MB` resident web RAM overhead; transient off-peak subprocess exits immediately after scoring.
- **Reversibility:** Fully additive table and standalone batch script; disabling the off-peak job or switching to numeric-only mode leaves the pipeline untouched.

## Alternatives rejected

- **Prompt an LLM to compare all pairs of articles in every multi-outlet event:** Rejected because comparing `~100+` multi-outlet events/day with full article text would exhaust the `~$100` SumoPod budget; `news_l2` alignment + `event_card.numbers()` + pre-filtered local `HfScorer` runs at `$0/day`.
- **Keep `HfScorer` warm in memory inside FastAPI for on-demand contradiction checks:** Rejected under ADR-040 (`2.43 GB` web commit, `13.12 GB` free of `31.37 GB` RAM; zero new resident ML models allowed); nightly precomputation inside `22:20–01:00` WIB into `event_contradictions` keeps web RAM increase at `0 MB`.
- **Compare numbers across articles without shared unit + metric-noun alignment and `update_progression` guard:** Rejected because unrelated numbers in the same article (e.g., revenue vs capex, or rising earthquake toll counts from 09:00 to 15:00 WIB) produce overwhelming false positives.

## Tickets

- `SYS-334` (#698): Outward cross-portal numeric-conflict alignment and off-peak NLI contradiction auditor (`event_contradictions`).
- **Reused existing references:** `#429` (`SYS-199`, inward NLI measurements), `#430` (`SYS-200`, `nli_shadow` natural set), `newscrawler/core/event_card.py`, `newscrawler/core/nli_check.py`.

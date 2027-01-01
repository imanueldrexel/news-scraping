# ADR-050: Multi-profile autonomous briefings compile cached EditionDoc daily PDFs and zero-LLM flash cards under strict ADR-037 and Pasal 93 shields

**Status:** proposed (2026-12-19) · **Deciders:** owner, architect, PM · **Tracker:** #708 · **Tickets:** SYS-337 #701 · **Related:** ADR-016, ADR-035, ADR-037, ADR-040, ADR-042 (`SYS-323` #684), ADR-045, #346 (`DBT-74`), closed `#665`, `#668`, `#669`, `#671`

## Context

Our Morning Brew v2 pipeline (`EditionDoc`, ReportLab PDF, HTML, and Telegram delivery; hardened in closed `#665`, `#668`, `#669`, `#671`) already produces crisp, grounded daily briefings, but it renders only a single global edition while rebuilding the heavy crawler stack (`#346` `DBT-74`). Corporate Secretary teams, equity-fund PMs, and ministry policy desks each watch a completely different slice of Indonesian news—yet if 50 client profiles each re-summarized overlapping macro or regulatory stories with an LLM, spend would scale linearly and leak risk across profiles. Think of it like a commercial kitchen preparing custom lunchboxes for 50 offices: you cook each core dish *once* in a shared pot (`event_summaries_cache`), pass every dish through the food-safety inspector (`source_check` + Pasal 93 veto), and then plate each office's exact menu into its own sealed box (`data/briefings/<profile_id>/`).

Verified baseline measurements on `newsaggregator` at `HEAD 78a2ccf` / `51df3f5` (read-only audit; logged in `EXPERIMENTS.md` `2026-12-19`):
- **Existing production rendering stack:** `EditionDoc` + ReportLab PDF + HTML + Telegram senders are live (`newsletter_digests` = `69` editions), already incorporating grounded `source_check` number verification and Indonesian newsletter formatting.
- **Prerequisite universe primitive (`SYS-323` #684, Phase 1):** `ADR-050` depends on `SYS-323` (#684), which will build `watch_specs` and `watch_expander.py` (`none`, `ksei_20pct`, `w_eff_5pct`, `controllers`, `top_k_comention`) across all 5 product modes (not yet present at `HEAD`).
- **Pasal 93 regex baseline (`EXPERIMENTS.md` `2026-12-19`):** Bare whole-word `beli`/`jual` matched `25.7%` of December `markets` articles on ordinary Indonesian phrases (`"daya beli"`, `"HUMI beli kapal tanker"`), proving the veto must target actionable investment-advice phrasing rather than bare verbs.
- **Unit-economics, schedule & legal constraints (ADR-037, SumoPod `~$100` budget):** Under ADR-037 (`"No LLM text in v1"`) and Pasal 93 UU Pasar Modal, all external/commercial profiles MUST default strictly to `headline_link_only` (`$0.00` LLM, `0` body prose, `0` stock prices). Cached LLM summaries (`event_summaries_cache`, `< $0.005/profile/day`, `~$0.05–$0.15/day` across 50 owner-internal profiles) are scoped strictly to `private_internal_summary` profiles (`is_owner_internal = TRUE`, or explicit `legal_clearance_ref` + `[owner]` decision gate). Live host sits at `2.43 GB` web commit and `13.12 GB` free RAM; daily compilation schedules outside the `03:00→04:01` crawl, `05:00` backup, and `06:00→06:10` personal newsletter slots.

## Decision

1. **Multi-profile briefing schema (`scripts/migrate_briefing_profiles.sql`, `SYS-337` #701).**
   - Create three additive Postgres tables:
     - `briefing_profiles(profile_id TEXT PRIMARY KEY, name TEXT NOT NULL, watch_id BIGINT NOT NULL REFERENCES watch_specs(watch_id), persona TEXT NOT NULL CHECK (persona IN ('corpsec_ir','equity_fund','ministry_reg','investigative')), delivery_mode TEXT NOT NULL DEFAULT 'headline_link_only' CHECK (delivery_mode IN ('headline_link_only','private_internal_summary')), is_owner_internal BOOLEAN NOT NULL DEFAULT FALSE, legal_clearance_ref TEXT, schedule_cron TEXT NOT NULL, channels TEXT[] NOT NULL, output_dir TEXT NOT NULL, enabled BOOLEAN NOT NULL DEFAULT true, updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), CHECK (delivery_mode = 'headline_link_only' OR is_owner_internal = TRUE OR legal_clearance_ref IS NOT NULL))`;
     - `event_summaries_cache(event_id BIGINT NOT NULL, prompt_version TEXT NOT NULL, summary_text TEXT NOT NULL, numbers_verified BOOLEAN NOT NULL, pasal93_clean BOOLEAN NOT NULL, llm_cost_usd DOUBLE PRECISION NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY (event_id, prompt_version))`;
     - `briefing_deliveries(delivery_id BIGSERIAL PRIMARY KEY, profile_id TEXT NOT NULL REFERENCES briefing_profiles(profile_id), digest_date DATE NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('daily_pdf','daily_html','telegram_digest','flash_card')), channel TEXT NOT NULL, artifact_path TEXT NOT NULL DEFAULT '', status TEXT NOT NULL, delivered_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE (profile_id, digest_date, kind, channel, artifact_path))` — using `NOT NULL DEFAULT ''` on `artifact_path` so `ON CONFLICT` is 100% idempotent on PostgreSQL 12.2 (where `NULL`s are distinct in `UNIQUE` constraints).
2. **Shared-cache multi-profile compiler (`scripts/compile_briefings.py`).**
   - **Daily `EditionDoc` pipeline:** Resolve each active profile's watched entity universe via `watch_expander.py` (`SYS-323` #684), select ranked events, contradictions (headline+link only, never internal excerpts per ADR-048), and silence gaps—**rendering IDX disclosure cards strictly optionally and omitting them cleanly whenever `idx_disclosures` is absent** (zero hard dependency on contingent ADR-046)—and compile isolated per-profile ReportLab PDF + HTML + Telegram digests strictly into `data/briefings/<profile_id>/<YYYY-MM-DD>/` so profile artifacts never collide or leak across recipients.
   - **Strict ADR-037 commercial copyright shield:** When `delivery_mode = 'headline_link_only'` (mandatory for all external/commercial profiles unless an explicit `[owner]` decision gate + non-null `legal_clearance_ref` approves otherwise), the compiler emits **strictly headline + outlet (+ `[Paywall]` tag) + WIB timestamp + official URL + our own derived metadata** (`W_eff` relation, media-group count, EWS tier)—making **`0` LLM summary calls (`$0.00` LLM)** and emitting **`0` article body excerpts**.
   - **Owner-internal summary cache + double guardrail:** For `private_internal_summary` profiles (`is_owner_internal = TRUE`, or legally cleared non-owner profiles after an explicit `[owner]` gate + `legal_clearance_ref`), generate each event summary **at most once** in `event_summaries_cache` (reused across all internal profiles watching that `event_id`). Every cached summary must pass:
     1. **`source_check` numeric verification:** `0` unsupported numbers or dates absent from canonical source articles;
     2. **Actionable Pasal 93 UU Pasar Modal regex veto:** deterministic blocklist targeting actionable investment-advice phrasing (`rekomendasi beli|rekomendasi jual|target harga|buy rating|strong buy|disarankan beli|disarankan jual|rekomendasi saham|akumulasi saham`)—never bare `beli`/`jual`—where any hit vetoes emission and falls back to headline+link.
   - **Zero-LLM flash crisis cards:** Intraday alerts (from ADR-045 `EWS`, ADR-049 `SILENCE_GAP`, plus optional ADR-046 `unfiled_media_story` if present) compile deterministically via templates at **`$0.00` LLM cost** with `< 4,096`-char Telegram bounds and idempotent `briefing_deliveries` logging.
   - **Resource & cost budget:** `$0.00` LLM on all commercial `headline_link_only` profiles and flash cards; `< $0.005/profile/day` marginal LLM spend on `private_internal_summary` owner-internal profiles (`~$0.05–$0.15/day` across 50 internal profiles), `0` new resident ML models, `< 300 MB` batch RSS, `0` web process RAM overhead.

## Pre-registered gates (ADR-035)

| Gate ID | Metric | Pass Bar | Sample / Method | Cost | Rollback / Off-switch Trigger |
|---|---|---|---|---|---|
| **G50-1 (Copyright & Pasal 93)** | Shield, DB CHECK & veto compliance | `0` unsupported numbers (`source_check`), `0` actionable Pasal 93 hits (and `0` false vetoes on `"daya beli"` / `"beli kapal"`), `0` body prose/LLM calls/prices in `headline_link_only` mode, DB `CHECK` blocks non-owner summaries without `legal_clearance_ref`, `0` LLM calls on flash cards | Unit + 10-day 3-persona replay (`SYS-337`) + `[owner]` gate before any non-owner summary profile | `< $0.15` replay | Force all profiles to `delivery_mode = 'headline_link_only'` immediately |
| **G50-2 (Cache & isolation)** | Dedup, PG 12.2 idempotency & tenant boundary | Each `event_id` summarized `<= 1` time across overlapping internal profiles; `0` cross-profile file writes; `0` duplicate `briefing_deliveries` on rerun (including `artifact_path = ''`); clean omission when `idx_disclosures` is absent | `newsaggregator_test` integration (`SYS-337`) | `$0` | Disable `compile_briefings.py` cron; existing global newsletter untouched |
| **G50-3 (Internal unit economics)** | Owner-internal marginal LLM spend | Marginal cost `< $0.005/profile/day` measured strictly on `private_internal_summary` (`is_owner_internal = TRUE`) profiles across 10-day 3-persona replay (`corpsec_ir`, `equity_fund`, `ministry_reg`); commercial `headline_link_only` profiles verified at `$0.00` | `scripts/replay_multi_briefings.py` (`SYS-337`), logged in `EXPERIMENTS.md` | `< $0.15` replay | Lower per-profile daily spend ceiling or switch to zero-LLM `headline_link_only` |

## Non-goals

- Refactoring the legacy global newsletter's crawler composition root (`#346` `DBT-74` remains an independent tech-debt ticket).
- Building multi-tenant web signup, Stripe/Mayar billing, or public SaaS user authentication.
- Sending unapproved commercial LLM prose summaries of paywalled articles (blocked by ADR-037 until legal sign-off).
- Adding stock prices, sparklines, or financial recommendations to any briefing.

## Consequences

- **User impact:** CorpSec/IR buyers, funds, and ministries receive tailored daily PDFs and instant zero-LLM flash cards scoped to their exact conglomerate or policy `WATCH` universe at pennies per client per month.
- **Operational load:** Three additive Postgres tables and one scheduled compiler script reusing `EditionDoc`/ReportLab/Telegram code already maintained in production.
- **RAM / cost:** `$0/day` for all commercial `headline_link_only` profiles and flash cards; `< $0.005/profile/day` (`~$0.05–$0.15/day` at 50 profiles) strictly for `private_internal_summary` owner-internal profiles; `0 MB` web RAM overhead.
- **Reversibility:** Fully additive tables and isolated `data/briefings/<profile_id>/` directories; existing `newsletter_digests` delivery stays untouched.

## Alternatives rejected

- **Run one full LLM summarization pass per client profile:** Rejected because 50 profiles watching overlapping macro/Danantara/OJK events would pay `50×` redundant LLM tokens and risk inconsistent numbers across clients; `event_summaries_cache` shares verified summaries once per `event_id`.
- **Generate intraday flash crisis cards via LLM:** Rejected because LLM latency and provider outages delay time-critical alerts, while deterministic template cards over verified metadata run in milliseconds at `$0/day` and cannot hallucinate numbers.
- **Build a brand-new React/Puppeteer PDF generator:** Rejected because our ReportLab `EditionDoc` pipeline (hardened in `#665`, `#668`, `#669`, `#671`) already works cleanly on Windows without headless Chromium RAM overhead.

## Tickets

- `SYS-337` (#701): Multi-profile autonomous briefing compiler (`briefing_profiles`, `event_summaries_cache`, zero-LLM flash cards).
- **Reused existing references:** `#346` (`DBT-74`, newsletter composition root), `SYS-323` (#684, `watch_specs`), closed Morning Brew v2 tickets `#665`, `#668`, `#669`, `#671`.

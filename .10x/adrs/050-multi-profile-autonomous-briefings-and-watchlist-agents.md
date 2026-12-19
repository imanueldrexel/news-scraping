# ADR-050: Multi-profile autonomous briefings compile cached EditionDoc daily PDFs and zero-LLM flash cards under strict ADR-037 and Pasal 93 shields

**Status:** proposed (2026-12-19) · **Deciders:** owner, architect, PM · **Tracker:** #708 · **Tickets:** SYS-337 #701 · **Related:** ADR-016, ADR-035, ADR-037, ADR-040, ADR-042 (`SYS-323` #684), ADR-045, #346 (`DBT-74`), closed `#665`, `#668`, `#669`, `#671`

## Context

Our Morning Brew v2 pipeline (`EditionDoc`, ReportLab PDF, HTML, and Telegram delivery; hardened in closed `#665`, `#668`, `#669`, `#671`) already produces crisp, grounded daily briefings, but it renders only a single global edition while rebuilding the heavy crawler stack (`#346` `DBT-74`). Corporate Secretary teams, equity-fund PMs, and ministry policy desks each watch a completely different slice of Indonesian news—yet if 50 client profiles each re-summarized overlapping macro or regulatory stories with an LLM, spend would scale linearly and leak risk across profiles. Think of it like a commercial kitchen preparing custom lunchboxes for 50 offices: you cook each core dish *once* in a shared pot (`event_summaries_cache`), pass every dish through the food-safety inspector (`source_check` + Pasal 93 veto), and then plate each office's exact menu into its own sealed box (`data/briefings/<profile_id>/`).

Verified baseline measurements on `newsaggregator` at `HEAD 78a2ccf`:
- **Existing production rendering stack:** `EditionDoc` + ReportLab PDF + HTML + Telegram senders are live (`newsletter_digests` = `69` editions), already incorporating grounded `source_check` number verification and Indonesian newsletter formatting.
- **Shared universe primitive (`SYS-323` #684):** `watch_specs` and `watch_expander.py` already define reusable deterministic entity universes (`none`, `ksei_20pct`, `w_eff_5pct`, `controllers`, `top_k_comention`) across all 5 product modes.
- **Unit-economics & legal constraints (ADR-037, SumoPod `~$100` budget):** Caching event summaries once per `event_id` collapses 50-profile marginal LLM cost to **`~$0.05–$0.15/day` total (`~$0.0075/profile/month`**, well under `< $0.005/profile/day`). Under ADR-037 and Pasal 93 UU Pasar Modal, commercial profiles must default to headline + outlet + official link + our own verified metadata (`0` paywalled body prose, `0` unapproved commercial LLM summaries of third-party prose, `0` stock prices, `0` buy/sell advice).

## Decision

1. **Multi-profile briefing schema (`scripts/migrate_briefing_profiles.sql`, `SYS-337` #701).**
   - Create three additive Postgres tables:
     - `briefing_profiles(profile_id TEXT PRIMARY KEY, name TEXT NOT NULL, watch_id TEXT NOT NULL REFERENCES watch_specs(watch_id), persona TEXT NOT NULL CHECK (persona IN ('corpsec_ir','equity_fund','ministry_reg','investigative')), commercial_mode TEXT NOT NULL DEFAULT 'headline_link_only' CHECK (commercial_mode IN ('headline_link_only','private_internal_summary')), schedule_cron TEXT NOT NULL, channels TEXT[] NOT NULL, output_dir TEXT NOT NULL, enabled BOOLEAN NOT NULL DEFAULT true, updated_at TIMESTAMPTZ NOT NULL DEFAULT now())`;
     - `event_summaries_cache(event_id BIGINT NOT NULL, prompt_version TEXT NOT NULL, summary_text TEXT NOT NULL, numbers_verified BOOLEAN NOT NULL, pasal93_clean BOOLEAN NOT NULL, llm_cost_usd DOUBLE PRECISION NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY (event_id, prompt_version))`;
     - `briefing_deliveries(delivery_id BIGSERIAL PRIMARY KEY, profile_id TEXT NOT NULL REFERENCES briefing_profiles(profile_id), edition_date DATE NOT NULL, delivery_kind TEXT NOT NULL CHECK (delivery_kind IN ('daily_pdf','daily_html','telegram_digest','flash_card')), artifact_path TEXT, status TEXT NOT NULL, delivered_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE (profile_id, edition_date, delivery_kind, artifact_path))`.
2. **Shared-cache multi-profile compiler (`scripts/compile_briefings.py`).**
   - **Daily `EditionDoc` pipeline:** Resolve each active profile's watched entity universe via `watch_expander.py` (`SYS-323` #684), select ranked events/disclosures/contradictions/silence gaps, and compile isolated per-profile ReportLab PDF + HTML + Telegram digests strictly into `data/briefings/<profile_id>/<YYYY-MM-DD>/` so profile artifacts never collide or leak across recipients.
   - **Strict ADR-037 commercial copyright shield:** When `commercial_mode = 'headline_link_only'` (the mandatory default for all external/commercial buyers), the compiler emits **strictly headline + outlet (+ `[Paywall]` tag) + WIB timestamp + official URL + our own derived metadata** (`W_eff` relation, media-group count, EWS tier, filing link)—making **`0` LLM summary calls** and emitting **`0` article body excerpts**.
   - **Private internal summary cache + double guardrail:** For `private_internal_summary` profiles (owner/internal use or legally cleared tiers), generate each event summary **at most once** in `event_summaries_cache` (reused across all profiles watching that `event_id`). Every cached summary must pass:
     1. **`source_check` numeric verification:** `0` unsupported numbers or dates absent from canonical source articles;
     2. **Pasal 93 UU Pasar Modal regex veto:** deterministic blocklist rejecting buy/sell/target-price/investment-recommendation phrasing (`beli`, `jual`, `rekomendasi saham`, `target harga`, `akumulasi saham`, `potensi cuan`)—any hit vetoes emission and falls back to headline+link.
   - **Zero-LLM flash crisis cards:** Intraday alerts (from ADR-045 `EWS`, ADR-046 `unfiled_media_story`, ADR-049 `SILENCE_GAP`) compile deterministically via templates at **`$0.00` LLM cost** with `< 4,096`-char Telegram bounds and idempotent `briefing_deliveries` logging.
   - **Resource & cost budget:** `< $0.005/profile/day` marginal LLM spend (`~$0.05–$0.15/day` across 50 profiles), `0` new resident ML models, `< 300 MB` batch RSS, `0` web process RAM overhead.

## Pre-registered gates (ADR-035)

| Gate ID | Metric | Pass Bar | Sample / Method | Cost | Rollback / Off-switch Trigger |
|---|---|---|---|---|---|
| **G50-1 (Copyright & Pasal 93)** | Shield & veto compliance | `0` unsupported numbers (`source_check`), `0` Pasal 93 regex hits, `0` body prose/prices in `headline_link_only` mode, `0` LLM calls on flash cards | Unit + 10-day 3-persona replay (`SYS-337`) | `< $0.15` replay | Force all profiles to `commercial_mode = 'headline_link_only'` immediately |
| **G50-2 (Cache & isolation)** | Dedup & tenant boundary | Each `event_id` summarized `<= 1` time across overlapping profiles; `0` cross-profile file writes; `0` duplicate `briefing_deliveries` on rerun | `newsaggregator_test` integration (`SYS-337`) | `$0` | Disable `compile_briefings.py` cron; existing global newsletter untouched |
| **G50-3 (Unit economics)** | Marginal LLM spend | Marginal cost `< $0.005/profile/day` measured across 10-day 3-persona replay (`corpsec_ir`, `equity_fund`, `ministry_reg`) | `scripts/replay_multi_briefings.py` (`SYS-337`), logged in `EXPERIMENTS.md` | `< $0.15` replay | Lower per-profile daily spend ceiling or switch to zero-LLM headline+link |

## Non-goals

- Refactoring the legacy 12:00 global newsletter's crawler composition root (`#346` `DBT-74` remains an independent tech-debt ticket).
- Building multi-tenant web signup, Stripe/Mayar billing, or public SaaS user authentication.
- Sending unapproved commercial LLM prose summaries of paywalled articles (blocked by ADR-037 until legal sign-off).
- Adding stock prices, sparklines, or financial recommendations to any briefing.

## Consequences

- **User impact:** CorpSec/IR buyers, funds, and ministries receive tailored daily PDFs and instant zero-LLM flash cards scoped to their exact conglomerate or policy `WATCH` universe at pennies per client per month.
- **Operational load:** Three additive Postgres tables and one scheduled compiler script reusing `EditionDoc`/ReportLab/Telegram code already maintained in production.
- **RAM / cost:** `< $0.005/profile/day` (`~$0.05–$0.15/day` at 50 profiles); `$0/day` for all `headline_link_only` and flash-card profiles; `0 MB` web RAM overhead.
- **Reversibility:** Fully additive tables and isolated `data/briefings/<profile_id>/` directories; existing `newsletter_digests` delivery stays untouched.

## Alternatives rejected

- **Run one full LLM summarization pass per client profile:** Rejected because 50 profiles watching overlapping macro/Danantara/OJK events would pay `50×` redundant LLM tokens and risk inconsistent numbers across clients; `event_summaries_cache` shares verified summaries once per `event_id`.
- **Generate intraday flash crisis cards via LLM:** Rejected because LLM latency and provider outages delay time-critical alerts, while deterministic template cards over verified metadata run in milliseconds at `$0/day` and cannot hallucinate numbers.
- **Build a brand-new React/Puppeteer PDF generator:** Rejected because our ReportLab `EditionDoc` pipeline (hardened in `#665`, `#668`, `#669`, `#671`) already works cleanly on Windows without headless Chromium RAM overhead.

## Tickets

- `SYS-337` (#701): Multi-profile autonomous briefing compiler (`briefing_profiles`, `event_summaries_cache`, zero-LLM flash cards).
- **Reused existing references:** `#346` (`DBT-74`, newsletter composition root), `SYS-323` (#684, `watch_specs`), closed Morning Brew v2 tickets `#665`, `#668`, `#669`, `#671`.

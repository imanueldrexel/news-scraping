# ADR-051: Longitudinal KSEI ownership diffs, ToS-gated IDX board rosters, and a strict one-way private quant export expand registry intelligence without polluting the news repo with prices

**Status:** proposed (2026-12-19) · **Deciders:** owner, architect, PM · **Tracker:** #708 · **Tickets:** SYS-338 #702, SRC-97 #703, OPS-88 #704 · **Related:** ADR-009 (§7–8), ADR-034, ADR-035, ADR-037 (D1), ADR-041 (`SYS-320` #680), ADR-042, ADR-046 (`OPS-87` #693), closed `#298`, `#479`

## Context

Two structural blind spots limit how far news-only intelligence can go for equity funds and KYC/compliance teams: first, we already store dated `as_of` KSEI ownership snapshots in `entity_relations` yet every query reads only the latest month—hiding silent `>= 1%` stake accumulations, exits, custodian shifts, and conglomerate re-wirings; second, Indonesia's common-name problem (`Budi Santoso`, `Rudi Setiawan`, `Budi Gunawan`) prevents safe person-level board-interlock and adverse-media KYC screening until we anchor executives to official registry keys. At the same time, our own private `Stock Signal 2.0` (`Springboard`) quant workflow can test point-in-time structural features from `newsaggregator`, provided a hard architectural firewall ensures stock prices and Yahoo EOD code **never** re-enter `news-scraping 2`. Think of it like maintaining an archival land-registry ledger paired with a one-way pneumatic mail tube to a separate research room: the ledger records every deed transfer and corporate officer cleanly, and envelopes only travel *out* of the archive—never back in.

Verified baseline measurements on `newsaggregator` at `HEAD 78a2ccf` (read-only audit):
- **Dated KSEI schema already exists (`migrate_entity_links_a1.sql:67`, closed `#298`):** `entity_relations` stores `6,863` rows keyed by `as_of` (`2026-10-30`; next monthly KSEI reminder `2027-01-07`) across `944` `listed_companies`, yet all readers query `max(as_of)` only.
- **Person-homonym blocker (ADR-041):** Without official director/commissioner registry keys, common names collide across KSEI and news (`Budi Santoso` `m=1,037`, `Rudi Setiawan` `m=519`, `Budi Gunawan` `m=154`). Official IDX company profiles publish ~10,000 directors and commissioners tied deterministically to `listed_companies.ticker`.
- **Binding ADR-009 & ADR-037 D1 firewall:** G1 ownership-contagion alpha failed (`#479`: `0.979x`, `p = 0.9927`), and ADR-037 D1 strictly prohibits displaying or redistributing stock prices/Yahoo EOD data in `news-scraping 2`. Any quant experimentation must remain strictly private, read-only, point-in-time (`as_of <= trade_date`), and external to `news-scraping 2`.

## Decision

1. **Monthly KSEI longitudinal ownership diff engine (`SYS-338` #702).**
   - Add migration `scripts/migrate_ksei_ownership_deltas.sql` creating `ksei_ownership_deltas(delta_id BIGSERIAL PRIMARY KEY, prev_as_of DATE NOT NULL, curr_as_of DATE NOT NULL, holder_entity_id BIGINT NOT NULL, target_entity_id BIGINT NOT NULL, prev_pct DOUBLE PRECISION NOT NULL, curr_pct DOUBLE PRECISION NOT NULL, delta_pct DOUBLE PRECISION NOT NULL, delta_kind TEXT NOT NULL CHECK (delta_kind IN ('new_entry','exit','accumulation','reduction','custodian_shift','group_rewire','seized_stake')), news_30d_count INT NOT NULL, is_unreported BOOLEAN NOT NULL, detected_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE (prev_as_of, curr_as_of, holder_entity_id, target_entity_id))`.
   - Implement `scripts/build_ksei_ownership_deltas.py` diffing consecutive KSEI `as_of` snapshots (`>= 1%` threshold or full entry/exit) at `$0/day` LLM cost:
     - Classify every shift into `new_entry`, `exit`, `accumulation`, `reduction`, `custodian_shift` (custodian/nominee change for same beneficial group), `group_rewire` (parent/holding chain change), or `seized_stake` (state/law-enforcement transfer such as Kejagung/KPK/PPA);
     - Cross-check trailing 30-day `entity_mentions` for `(holder, target)` to set `news_30d_count` and `is_unreported = (news_30d_count == 0)` (surfacing silent stake moves missed by all 38 newsrooms);
     - **0.01% conservation guard:** Verify per-issuer ownership conservation when an entity alias re-resolves between snapshots—if a disappeared holder ID and newly appeared holder ID on the same issuer sum to `|delta_pct| <= 0.01%` with high name/alias similarity, link them as an alias continuity event and emit **`0` false `new_entry`/`exit` deltas**.
2. **ToS-gated polite IDX company-profile director & commissioner roster ingest (`SRC-97` #703).**
   - **Mandatory `[owner]` ToS gate:** Consistent with `OPS-87` (#693), obtain explicit owner ToS sign-off on polite metadata ingestion of public IDX company-profile board rosters before any scheduled scrape runs (`0` WAF/Cloudflare evasion ever).
   - Add migration `scripts/migrate_company_board_members.sql` creating `company_board_members(as_of DATE NOT NULL, ticker TEXT NOT NULL, entity_id BIGINT REFERENCES entities(id), person_registry_key TEXT NOT NULL, full_name TEXT NOT NULL, role_title TEXT NOT NULL, is_commissioner BOOLEAN NOT NULL, is_independent BOOLEAN NOT NULL DEFAULT false, linked_person_entity_id BIGINT REFERENCES entities(id), PRIMARY KEY (as_of, ticker, person_registry_key, role_title))`.
   - Implement `scripts/fetch_idx_boards.py` enforcing `<= 1 req/5s`, deterministic `listed_companies.ticker` anchoring, registry-keyed `person_registry_key` generation, and a deterministic board-interlock query (`find_board_interlocks(entity_id)`) exposing exact shared directors/commissioners across issuers. Store strictly public corporate officer names and titles (`0` private contact details, NIK, or home addresses under UU PDP).
3. **One-way private read-only `newsaggregator -> Stock Signal 2.0` shadow export contract (`OPS-88` #704).**
   - Implement `scripts/export_springboard_features.py` running strictly under `SET TRANSACTION READ ONLY` to export point-in-time structural and media features (`ksei_ownership_deltas`, `entity_effective_ownership`, `event_framing_scores`, `early_warning_signals`, `disclosure_media_links`) as deterministic Parquet/CSV files for external `Stock Signal 2.0` research.
   - **Strict anti-lookahead guard:** Every exported feature row must satisfy `as_of <= trade_date` and `published_at <= cutoff_ts`; any future timestamp raises `LookaheadViolationError` in strict mode, eliminating the lookahead bias present in static-snapshot studies.
   - **Automated static/CI price-free boundary guard:** Add a unit/CI check in `tests/unit/test_ops88_acceptance.py` scanning `newscrawler/` and active `scripts/` to fail immediately if any non-test module imports `yfinance`, references Yahoo EOD price ingestion, or creates a price/OHLCV table inside `news-scraping 2`.
   - **Resource & cost budget:** `$0.00/day` ongoing LLM cost (`~$0.10` one-time ADR-035 board-disambiguation eval), `< 200 MB` batch RSS, `0 MB` web RAM overhead.

## Pre-registered gates (ADR-035)

| Gate ID | Metric | Pass Bar | Sample / Method | Cost | Rollback / Off-switch Trigger |
|---|---|---|---|---|---|
| **G51-1 (KSEI conservation)** | Alias-stability & diff accuracy | `0` false `new_entry`/`exit` deltas when an alias re-resolves within `<= 0.01%`; `100%` of 7 delta kinds + `is_unreported` exact | Unit + `newsaggregator_test` integration + read-only `--dry-run` (`SYS-338`) | `$0` | Abort delta write on conservation violation; retain prior `as_of` |
| **G51-2 (IDX boards ToS & precision)** | Owner gate & disambiguation | Explicit `[owner]` ToS sign-off; `<= 1 req/5s`; board-to-news `PERSON` disambiguation Wilson LB `>= 0.95` | Polite probe + `judge_panel.py` (`SRC-97`), logged in `EXPERIMENTS.md` | `~$0.10` one-time | Cancel `SRC-97` if ToS/WAF blocks; keep `linked_person_entity_id = NULL` for ambiguous names |
| **G51-3 (Quant firewall)** | Anti-lookahead & price-free repo | `0` rows with `as_of > trade_date`; `0` DB writes (`READ ONLY`); `0` `yfinance`/price imports or OHLCV tables in active repo | Unit static scan + `newsaggregator_test` integration (`OPS-88`) | `$0` | Fail CI immediately on any price import or lookahead violation |

## Non-goals

- Displaying stock prices, charts, returns, or Yahoo EOD data anywhere in `news-scraping 2` (ADR-037 D1; hard kill-list).
- Marketing ownership deltas or board interlocks as a commercial stock-alpha signal (ADR-009 G1 null `#479`).
- Bypassing Cloudflare/WAF on `idx.co.id` or scraping private executive PII (NIK, phone, email, address).
- Writing trading strategies or backtest code inside `news-scraping 2` (those live exclusively in the external `Stock Signal 2.0` repo).
- Ingesting LPSE/INAPROC procurement or SIPP/KPK court dockets before board person keys stabilize.

## Consequences

- **User impact:** Equity funds gain a unique `is_unreported` silent-accumulation radar on monthly KSEI filings; legal/KYC/CorpSec teams unlock true cross-company board interlocks anchored to official IDX officer keys; personal quant research gets clean, lookahead-free shadow exports without jeopardizing the commercial product's price-free license compliance.
- **Operational load:** Two additive Postgres tables, one monthly KSEI diff job, one ToS-gated quarterly/monthly IDX board fetcher, one read-only export script, and one fast CI boundary test.
- **RAM / cost:** `$0.00/day` ongoing LLM cost (`~$0.10` one-time disambiguation eval); `< 200 MB` batch RSS; `0 MB` web RAM overhead.
- **Reversibility:** Fully additive tables and standalone scripts; stopping the export or board fetcher leaves all news/graph features unaffected.

## Alternatives rejected

- **Compute KSEI deltas on the fly without a conservation guard:** Rejected because every time an entity canonicalisation batch merges or renames a shareholder alias, a naive SQL `EXCEPT` produces fake `100%` `exit` + `new_entry` alerts; the `0.01%` conservation guard blocks alias-churn false alarms.
- **Infer corporate directors solely from news articles without IDX board rosters:** Rejected because news rarely lists independent commissioners or quiet holding-company directors, and common names collide severely without registry keys (ADR-041).
- **Store EOD stock prices inside `newsaggregator` for faster quant joins:** Rejected permanently under ADR-037 D1 (IDX Display license risk + commercial contamination); the one-way read-only shadow export enforces clean separation.

## Tickets

- `SYS-338` (#702): Monthly KSEI longitudinal ownership diff engine (`ksei_ownership_deltas`) with `0.01%` conservation guard.
- `SRC-97` (#703): Polite ToS-gated IDX company-profile director/commissioner roster ingest (`company_board_members`) and board interlocks.
- `OPS-88` (#704): One-way private read-only `newsaggregator -> Stock Signal 2.0` shadow export contract and price-free CI boundary guard.
- **Reused existing references:** ADR-009 §7–8, ADR-037 D1, `OPS-87` (#693, IDX ToS compliance pattern), closed `#298` (KSEI import), `#479` (G1 null record).

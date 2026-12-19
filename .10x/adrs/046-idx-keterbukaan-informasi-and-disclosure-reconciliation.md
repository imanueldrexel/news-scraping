# ADR-046: Official IDX Keterbukaan Informasi metadata is ingested after a ToS gate to power two-way Disclosure-to-Media reconciliation

**Status:** proposed (2026-12-19) · **Deciders:** owner, architect, PM · **Tracker:** TBD (Stage 2B) · **Tickets:** OPS-87 #693, SRC-96 #694, SYS-331 #695 · **Related:** ADR-035, ADR-037 (v1.5 follow-up), ADR-041, ADR-042, ADR-043, #586 (`SYS-278`)

## Context

Even a fast news-portal poller still waits on journalists to spot and write up corporate announcements, and headline regex badges failed 4 out of 5 materiality categories (`DIVIDEN`, `LABA/LK`, `RIGHTS ISSUE/PP`, `M&A`) when tested in `SYS-278` (#586). This ADR introduces a ToS-gated, metadata-only ingestion of official IDX Keterbukaan Informasi filings—storing strictly ticker, official filing category, title, publish timestamp, and official IDX URL with zero PDF redistribution—and joins it two ways against our media stream to flag both uncovered filings and unfiled multi-outlet rumors. Think of it like checking the airport's official departure board side by side with passenger chatter in the terminal: you instantly see both an official gate change nobody noticed yet and a swirling rumor the airline hasn't posted on the board.

Verified baseline measurements on `newsaggregator` at `HEAD 78a2ccf`:
- **Regex badge failure (`SYS-278` #586, ADR-037 E1b):** Only `[SUSPENSI/UMA]` passed the Wilson LB `>= 0.95` bar (`148/150`, LB `0.9527`); `DIVIDEN` (`0.7655`), `LABA/LK` (`0.8030`), `RIGHTS ISSUE/PP` (`0.8816`), `M&A` (`0.6155`), and `INSIDER` (dropped for supply `35`) all failed. Official IDX filing categories replace fragile headline regexes with 100% authoritative labels.
- **Ticker anchor precision gap (ADR-037 Context):** News-article LLM ticker links have only `54.4%` code-anchor precision and suffer 9 live acronym collisions (`SYS-320` #680); IDX Keterbukaan Informasi filings carry the exact exchange-assigned `listed_companies.ticker` (`944` active issuers).
- **Legal & commercial boundary (ADR-037 v1.5 & D1):** IDX Display price data requires a ~Rp 2.3M/mo license + PT and remains strictly excluded. Public disclosure metadata + deep links to IDX's own page carry a distinct legal profile from PDF body redistribution, so an explicit `[owner]` ToS compliance gate (`OPS-87` #693) must pass before any scheduled scraper (`SRC-96` #694) runs.

## Decision

1. **Mandatory `[owner]` ToS compliance gate & polite endpoint probe (`OPS-87` #693 — hard blocker for `SRC-96`).**
   - Build read-only `scripts/probe_idx_disclosures.py` making at most `1 req/5s` with an explicit User-Agent and checking `robots.txt`, verifying public IDX Keterbukaan Informasi listing accessibility, WAF/Cloudflare status, and metadata-only parsing (`0` DB writes, `0` PDF downloads).
   - Record an explicit `[owner]` go/no-go decision on `OPS-87` (#693) covering commercial display of metadata + official link (zero PDF redistribution). If ToS or Cloudflare/WAF blocks polite access, `SRC-96` and `SYS-331` halt cleanly—no WAF/Cloudflare evasion is ever permitted.
2. **Polite metadata-only IDX disclosure scraper & `idx_disclosures` table (`SRC-96` #694).**
   - Add migration `scripts/migrate_idx_disclosures.sql` creating `idx_disclosures(filing_id TEXT PRIMARY KEY, ticker TEXT NOT NULL, entity_id BIGINT REFERENCES entities(id), category TEXT NOT NULL, title TEXT NOT NULL, published_at TIMESTAMPTZ NOT NULL, official_url TEXT NOT NULL, fetched_at TIMESTAMPTZ NOT NULL DEFAULT now())` with an index on `(entity_id, published_at DESC)` and **zero PDF blob or extracted PDF body columns**.
   - Implement `scripts/fetch_idx_disclosures.py` enforcing `<= 1 req/5s`, exponential backoff on `429`/`503`, clean halt on `403`/WAF, idempotent `ON CONFLICT (filing_id) DO NOTHING/UPDATE`, and 100% deterministic `listed_companies.ticker` → `entities.id` anchoring (unknown/delisted tickers persist `entity_id = NULL` with `0` fuzzy matching).
3. **Two-way Disclosure ↔ Media reconciliation engine (`SYS-331` #695).**
   - Add migration `scripts/migrate_disclosure_media_links.sql` creating `disclosure_media_links(link_id BIGSERIAL PRIMARY KEY, filing_id TEXT REFERENCES idx_disclosures(filing_id), event_id BIGINT REFERENCES events(event_id), entity_id BIGINT NOT NULL, link_kind TEXT NOT NULL CHECK (link_kind IN ('filing_first','media_first','uncovered_filing','unfiled_media_story')), lead_lag_minutes DOUBLE PRECISION, media_group_count INT NOT NULL DEFAULT 0, detected_at TIMESTAMPTZ NOT NULL DEFAULT now())`.
   - Implement `scripts/reconcile_disclosures_media.py` running nightly (and hookable from the fast lane):
     - **`filing_first` / `media_first`:** matches `idx_disclosures` and canonical ADR-036 `events` sharing canonical `entity_id` within `[-24h, +72h]`, recording exact `lead_lag_minutes`;
     - **`uncovered_filing`:** flags official IDX filings with `0` matching media articles for that `entity_id` within `24h` (high-value alpha/coverage gap for equity funds);
     - **`unfiled_media_story`:** flags media events touching a listed `entity_id` across `>= 2` distinct media groups (ADR-043) with `0` matching IDX filing within `72h`, excluding `Tier F`/`Tier L` analyst/recap noise (ADR-037) and `SYS-320` collision tickers (CorpSec early warning of IDX "request for explanation").
   - **Resource & cost budget:** `$0.00/day` ongoing LLM cost (`~$0.10` one-time ADR-035 reconciliation panel eval), `< 150 MB` batch RSS, `0` PDF disk storage, `0` new resident ML models.

## Pre-registered gates (ADR-035)

| Gate ID | Metric | Pass Bar | Sample / Method | Cost | Rollback / Off-switch Trigger |
|---|---|---|---|---|---|
| **G46-1 (Legal/ToS)** | Owner compliance & polite access | Explicit `[owner]` approval on `OPS-87` (#693); `0` PDF bytes downloaded; `robots.txt`/WAF clean | Polite probe + owner sign-off (`OPS-87`) | `$0` | Cancel `SRC-96` & `SYS-331` immediately if ToS or WAF rejects polite access |
| **G46-2 (Ticker anchor)** | Deterministic resolution & idempotency | `100%` active IDX tickers resolve to canonical `entity_id`; `0` duplicates on replay; `<= 1 req/5s` | Unit + `newsaggregator_test` integration (`SRC-96`) | `$0` | Pause scheduled fetch on HTTP `403` or schema drift |
| **G46-3 (Reconciliation)** | Match & unfiled-story precision | One-sided 95% Wilson LB `>= 0.92` on `disclosure_media_links` & `unfiled_media_story` flags | Frozen-seed `>= 100` sample via `judge_panel.py` (`SYS-331`), logged in `EXPERIMENTS.md` | `~$0.10` one-time | Tighten `unfiled_media_story` min media groups (`2 -> 3`) or hide flag if LB `< 0.92` |

## Non-goals

- Downloading, parsing, OCR-ing, summarizing, or redistributing IDX PDF attachment contents.
- Bypassing Cloudflare, CAPTCHAs, or WAF rate limits on `idx.co.id` (hard kill-list).
- Displaying stock prices or intraday returns alongside disclosures (ADR-037 D1).
- Generating LLM commentary or financial advice on filings (Pasal 93 UU Pasar Modal guard).
- Ingesting OJK/BI/DPR/JDIH regulation lists (deferred to Phase 3).

## Consequences

- **User impact:** CorpSec teams receive an immediate warning when `>= 2` independent media groups publish a story on their issuer with no IDX filing on record (before IDX sends a formal explanation request), while equity analysts spot material filings completely ignored by newsrooms.
- **Operational load:** One polite scheduled metadata fetcher (gated behind `OPS-87`), two additive Postgres tables, and one `< 10 s` reconciliation job.
- **RAM / cost:** `$0.00/day` LLM spend, `< 150 MB` batch RAM, minimal Postgres storage (`~100–300` metadata rows/day).
- **Reversibility:** Fully additive; disabling the fetcher and reconciliation job restores prior state with zero impact on corpus crawling or RAG.

## Alternatives rejected

- **Keep trying to expand headline-regex badges for `DIVIDEN`, `LABA/LK`, `M&A`, `RIGHTS ISSUE`:** Rejected empirically by `SYS-278` (#586), where all four failed the ADR-035 Wilson LB `>= 0.95` bar (`0.6155–0.8816`); primary IDX categories solve the problem deterministically at the source.
- **Download and redistribute full IDX disclosure PDFs + LLM summaries:** Rejected on legal/ToS risk, disk/bandwidth cost, and LLM spend; metadata + deep link to the official IDX URL delivers the full reconciliation moat cleanly.
- **Scrape `idx.co.id` first and check ToS later:** Rejected because commercial product compliance requires explicit owner sign-off (`OPS-87` AC3) before building production ingestion.

## Tickets

- `OPS-87` (#693): `[owner]` IDX Keterbukaan Informasi ToS compliance gate and polite endpoint probe (blocks `SRC-96`).
- `SRC-96` (#694): Polite IDX Keterbukaan Informasi metadata scraper and `idx_disclosures` table.
- `SYS-331` (#695): Two-way IDX Disclosure ↔ Media reconciliation engine (uncovered filings and unfiled rumors).
- **Reused existing references:** ADR-037 v1.5 follow-up, `#586` (`SYS-278`, E1b event-badge benchmark).

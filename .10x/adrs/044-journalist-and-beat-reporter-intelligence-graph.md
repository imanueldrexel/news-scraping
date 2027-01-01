# ADR-044: Populated article bylines are normalized into a beat-stratified Journalist Intelligence Graph with explicit coverage disclosure

**Status:** proposed (2026-12-19) · **Deciders:** owner, architect, PM · **Tracker:** #708 · **Tickets:** SYS-329 #690 · **Related:** ADR-035, ADR-041, ADR-043, #657 (`SRC-90`), #659 (`SRC-91`)

## Context

Over half of our corpus already records who wrote each article in `articles.writer`, yet that column sits completely unused while corporate communications and IR teams spend hours guessing which specific reporter actually breaks stories on their company or sector. This ADR normalizes existing `articles.writer` bylines into a clean Journalist & Beat-Reporter Knowledge Graph—ranking reporters by beat, covered entities, and first-mover win rate while disclosing each portal's byline coverage rate so sparse outlets are never misinterpreted. Think of it like organizing a stack of business cards already sitting in your desk drawer by industry beat and track record, while stamping a clear note on any folder where half the cards have no name printed.

Verified baseline measurements on `newsaggregator` at `HEAD 78a2ccf` / `51df3f5` (read-only audit; logged in `EXPERIMENTS.md` `2026-12-19`):
- **Dormant corpus asset (`articles.writer` is `JSONB` array):** `216,518 / 388,878` articles (`55.7%`) hold non-empty `JSONB` writer arrays, `172,975` rows are empty `[]`, and **`16/38` portals sit at `0%` byline coverage** (including `ANTARANEWS`, `CNBC`, `CNN`, `OKEZONE`, `LIPUTAN6`, `BERITASATU`, `EMITENNEWS`, `MEDIAINDONESIA`). Zero downstream readers consume `articles.writer` today.
- **Known dirty byline patterns:** Dominant dirt is multiline `"Penulis: X \n\n Editor: Tim Y"` and `"Sumber:  Reuters"` (`1,909` rows), alongside generic desk/wire labels (`"Tim detikFinance"`, `"Redaksi"`, `"Antara"`), pipe-delimited reporter/editor strings (`97` rows), and initials (`"(DH/MT)"`, related open scraper bugs `#657` `SRC-90` and `#659` `SRC-91`).
- **Uneven portal coverage & timestamp dependency:** Because 16/38 portals have `0%` bylines, mandatory per-outlet coverage disclosure is non-negotiable, and beat-stratified first-mover rates inherit ADR-043's timestamp-eligibility boundary (`INVESTORID`, `EMITENNEWS`, `OKEZONE` excluded from speed stats until `SRC-95` #683 lands).

## Decision

1. **Deterministic byline normalizer (`newscrawler/core/byline_normalizer.py`, `SYS-329` #690).**
   - Unpack `articles.writer` `JSONB` arrays safely (skipping `[]`/`NULL`), strip multiline `"Penulis: ... \n\n Editor: ..."` and `"Sumber: ..."` (`1,909` rows) wrappers as well as role prefixes/suffixes (`Reporter:`, `Penulis:`, `Editor:`, `Kontributor:`, outlet suffixes, parenthetical codes), split multi-author strings cleanly, and drop editor-only tags so attribution credits the reporting journalist.
   - Classify generic desks, wire agencies, and initials-only strings (`Tim ...`, `Redaksi`, `Admin`, `Antara`, `Reuters`, `Bloomberg`, `INITIALS_ONLY_RE`) as `is_desk_or_wire = true` so they never appear as individual journalist profiles.
   - Key individual profiles strictly as `(normalized_name, source)`—never merging identical names across different portals without verified move evidence.
2. **Additive journalist schema & nightly builder (`scripts/migrate_journalist_graph.sql`, `scripts/build_journalist_graph.py`).**
   - Create `journalist_profiles(journalist_id BIGSERIAL PRIMARY KEY, source TEXT NOT NULL, canonical_name TEXT NOT NULL, raw_variants TEXT[] NOT NULL, is_desk_or_wire BOOLEAN NOT NULL DEFAULT false, articles_90d INT NOT NULL, first_seen DATE, last_seen DATE, UNIQUE (source, canonical_name))`.
   - Create `journalist_beat_stats(as_of DATE, journalist_id BIGINT REFERENCES journalist_profiles(journalist_id), beat TEXT, articles_90d INT, first_mover_wins INT, first_mover_eligible INT, first_mover_rate DOUBLE PRECISION, top_entity_ids BIGINT[], outlet_byline_coverage_pct DOUBLE PRECISION NOT NULL, PRIMARY KEY (as_of, journalist_id, beat))`.
   - Join `articles.writer` (`JSONB`) → `sitemaps` → `event_members` → `events` and `entity_mentions` (filtered by `SYS-320` #680 `CLEAN_ENTITY_TYPES`) nightly inside `22:20–01:00` WIB in `< 15 s` and `< 200 MB` RSS at `$0.00/day` LLM cost.
   - Compute `first_mover_rate` strictly on timestamp-eligible portals (`ADR-043` `timestamp_excluded = false`), and persist `outlet_byline_coverage_pct` on every row so every UI card and export discloses the parent outlet's byline completeness.
3. **Privacy & UU PDP boundary:** Store strictly public editorial byline names already published on news articles plus aggregated beat/entity counts—zero personal emails, phone numbers, home addresses, or scraped social profiles.

## Pre-registered gates (ADR-035)

| Gate ID | Metric | Pass Bar | Sample / Method | Cost | Rollback / Off-switch Trigger |
|---|---|---|---|---|---|
| **G44-1 (Normalization)** | Individual profile precision | `n=200`: one-sided 95% Wilson LB `>= 0.90` (`<= 13/200` errors, `93.5%`); `0` generic desk/wire/initials tokens promoted as individuals | Calibrated `judge_panel.py --task byline_norm` (`data/intel_eval/byline_norm_guide.md`, `>= 30` constructed anchors, `>= 10` failing desk/wire/editor/initials cases, `agreement >= 0.90`, `kappa >= 0.60`, `>= 3/4` failing recall; `SYS-329`), logged in `EXPERIMENTS.md` | `~$0.10` one-time | Tighten desk/wire stoplist and rebuild derived tables |
| **G44-2 (Coverage disclosure)** | Parent-outlet transparency | `100%` of `journalist_beat_stats` rows carry exact non-null `outlet_byline_coverage_pct` in `[0.0, 100.0]` | Unit + `newsaggregator_test` integration (`SYS-329`) | `$0` | Block surface exposure until coverage footer is rendered |
| **G44-3 (Speed eligibility)** | Timestamp cleanliness | `0` first-mover rates computed for `timestamp_excluded = true` portals | Unit + integration (`SYS-329`) | `$0` | Set `first_mover_rate = NULL` on excluded portals |

## Non-goals

- Scraping or enriching journalist contact details (emails, WhatsApp, LinkedIn, X handles) — strictly excluded under UU PDP privacy boundaries.
- Fixing body-leaked bylines inside individual portal scrapers (`#657` `SRC-90`, `#659` `SRC-91` remain separate scraper bugs).
- Fuzzy cross-outlet journalist identity merging (e.g., guessing whether "Budi Santoso" at Portal A is the same person who moved to Portal B).
- Building journalist-level sentiment or "friend/foe" scoring without an ADR-035 framing bar.

## Consequences

- **User impact:** IR and corporate comms teams immediately see which specific beat reporters consistently break `corporate_action`, `earnings_report`, or `legal_case` coverage on their conglomerate, backed by honest outlet coverage-rate context.
- **Operational load:** One additive migration and one `< 15 s` nightly SQL/Python aggregation script over existing `articles.writer` data; zero scraper changes required.
- **RAM / cost:** `$0.00/day` ongoing LLM cost (`~$0.10` one-time normalization audit), `< 200 MB` batch RSS, `0 MB` web process RAM overhead.
- **Reversibility:** 100% derived tables; dropping `journalist_profiles` and `journalist_beat_stats` leaves the rest of the pipeline untouched.

## Alternatives rejected

- **Use an LLM to parse all 216,518 `articles.writer` strings:** Rejected because byline formats come from 36 fixed CMS templates; deterministic regex/stoplist rules run in seconds at `$0/day` and are trivially unit-tested.
- **Merge journalists globally by name across all 38 portals:** Rejected because common Indonesian names collide heavily (proven by KSEI person-homonym diagnostics in ADR-041); keying on `(normalized_name, source)` eliminates false merges.
- **Hide outlet coverage gaps and present raw top-10 reporter lists:** Rejected because portals with 95% byline capture would appear artificially dominant over portals with 20% capture; mandatory `outlet_byline_coverage_pct` preserves analytical trust.

## Tickets

- `SYS-329` (#690): Normalize `articles.writer` bylines into `journalist_profiles` and beat-reporter first-mover stats.
- **Reused existing references:** `#657` (`SRC-90`, IDNFINANCIALS body-glued initials), `#659` (`SRC-91`, BLOOMBERGTECHNOZ body wire byline).

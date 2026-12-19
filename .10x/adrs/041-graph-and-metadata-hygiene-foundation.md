# ADR-041: Clean entity resolution, role persistence, calibrated event_type, and exact timestamps precede every graph and media intelligence feature

**Status:** proposed (2026-12-19) · **Deciders:** owner, architect, PM · **Tracker:** TBD (Stage 2B) · **Tickets:** SYS-319 #679, SYS-320 #680, SYS-321 #681, SYS-322 #682, SRC-95 #683 · **Related:** ADR-009, ADR-034, ADR-035, ADR-036, ADR-037, #315, #480, #497, #502, #505, #584, #603

## Context

Every graph algorithm and media-speed metric amplifies whatever dirt sits in the underlying entity and timestamp tables, so shipping ownership radars or breaking-news leaderboards on uncleaned joins creates false alerts that erode user trust on day one. Phase 0 fixes five concrete data leaks—discarded speaker roles, acronym and person-homonym collisions, split entity hubs, unmeasured `event_type` precision, and missing/rounded article timestamps—before any Phase 1–2 intelligence product ships. Think of it like calibrating a kitchen's measuring cups and washing the ingredients before cooking five dishes from the same pantry: ten minutes of prep prevents every dish from inheriting the same off-flavor.

Verified baseline measurements on `newsaggregator` at `HEAD 78a2ccf` (read-only audit, `transaction_read_only = on`):
- **Discarded speaker roles (`knowledge_extractor.py:104` & `400-413`):** The extraction prompt already requests and pays LLM tokens for `persons: [{"name": "string", "role": "string"}]`, yet `_process_extraction` extracts only `p.get("name")` and drops `role` before calling `_insert_mention`.
- **Graph contamination (`entity_mentions` 3,545,786 rows; `entities` 445,672 rows; `entity_comentions` 683,277 rows):** Unfiltered graph loads pull in `LOCATION` nodes, 21 matches against `data/rail_eval/credited_sources.json` (19 wire/outlet sources plus `Irna`/`Bloomberg` homonyms), and 2,339 initials-only `PERSON` rows (`S`, `MF`, `A.B.`).
- **9 live ticker acronym collisions:** In addition to the 4 initially flagged collisions (`NATO`, `NASA`, `MINA`, `GOLD`), live Louvain and PPR diagnostics exposed 5 more active collisions—`META` (pulling Nvidia/Jensen Huang/Zuckerberg into *PT Nusantara Infrastructure Tbk*, community #15), `PSSI` (contaminating Thohir–Saratoga–Adaro with football coverage, community #12), `KBRI`, `TIFA` (100% legal-case PPR false-positive seed from *Dokter Tifa*), and `TOBA`. Meanwhile `entities.subtype='emiten'` does not guarantee an IDX anchor; `listed_companies` holds `944` official tickers (`entities.ticker IS NOT NULL`).
- **KSEI person-homonym collisions:** Auto-joining KSEI individual shareholders to news `PERSON` entities collides common names: `Budi Santoso` (Trade Minister, `m=1,037`, #96 IDX betweenness vs `SRSN 9.9%`), `Rudi Setiawan` (Police/KPK, `m=519` vs `COAL 2.84%`), `Budi Gunawan` (`m=154` vs `TRUK 5.0%`), plus single-token holders (`Sudirman`, `Hendra`, `Ridwan`, `Sutrisno`, `Suyanto`, `Rudy`, `Hartono`). Verified multi-word principals (`Andi Syamsuddin Arsyad`, `Low Tuck Kwong`, `Prajogo Pangestu`, `Edwin Soeryadjaya`, `Dony Oskaria`, `Maruarar Sirait`, `Sakti Wahyu Trenggono`) resolve cleanly.
- **High-impact split hubs:** `Danantara` is fragmented across `119` entity IDs (`m=8,145`), `Andi Syamsuddin Arsyad`/`Haji Isam` across `18` IDs (`m=834`), `Kementerian ATR/BPN` across `16` IDs (`m=2,583`), and `TRIM` carries a truncated legal name (`Trimegah Sekuritas Indonesia T`).
- **Unverified `event_type` precision:** `knowledge_extractor.py:95-99` defines 16 closed `EVENT_TYPES`, but only inter-model agreement (`0.76-0.80`) has ever been measured—zero gold precision bar exists under ADR-035.
- **Missing & rounded `sitemaps.published_at`:** `4` portals store `0%` `published_at` (`INVESTORID` 3,016 articles / 32% IDX; `EMITENNEWS` 1,278 articles / 92% business; `OKEZONE` 2,772 articles; `TIRTO` 60, Cloudflare-blocked `#569`). Another `4` portals suffer `:00:00` hour-rounding skew far above the ~1.7% uniform expectation: `IDNFINANCIALS` (`28.4%`), `BLOOMBERGTECHNOZ` (`15.1%`), `DETIK` (`14.2%`), and `WARTAEKONOMI` (`10.4%`). Base `Crawler._get_published_at` (`crawler.py:650`) reads sitemap `<news:publication_date>` only, missing article-page JSON-LD/meta timestamps.

## Decision

1. **Persist `persons[].role` at `$0` extra LLM cost (`SYS-319` #679).**
   - Add additive migration `scripts/migrate_entity_mentions_role_text.sql`: `ALTER TABLE entity_mentions ADD COLUMN IF NOT EXISTS role_text TEXT NULL;`. Historical rows stay `NULL` with zero table rewrite.
   - Update `newscrawler/core/knowledge_extractor.py` lines `400-413` and `_insert_mention` to strip, normalize whitespace, truncate to `<= 200` chars, and persist `role_text` for `PERSON` mentions (`NULL` when empty/missing or on `ORG`/`LOCATION` mentions). Prompt text and token spend remain unchanged (`$0` delta).
2. **Centralize the clean-graph filter, 9-ticker collision guard, and KSEI person-homonym guard (`SYS-320` #680).**
   - Add `newscrawler/core/clean_graph.py` as the single shared filter imported by every graph, drift, PPR, and watch consumer:
     - keep strictly `entity_type IN ('PERSON', 'ORG')` (drop all `LOCATION`);
     - drop all names matching frozen `data/rail_eval/credited_sources.json` (plus `Irna`/`Bloomberg` wire homonyms);
     - drop initials-only persons (`INITIALS_ONLY_RE` from `comentions.py:45`).
   - Extend `newscrawler/core/reference/ticker_collisions.txt` (and its collision guard consumer) so all 9 live collisions (`META`, `PSSI`, `KBRI`, `TIFA`, `TOBA`, `NATO`, `NASA`, `MINA`, `GOLD`) require finance context before linking, and enforce that IDX membership across graph code anchors strictly on `entities.ticker IS NOT NULL` (never `subtype='emiten'`).
   - Add a deterministic KSEI person-homonym guard blocking automatic KSEI-holder-to-news joins for single-token names and verified collision names (`Budi Santoso`, `Rudi Setiawan`, `Budi Gunawan`, plus future config entries) until registry person keys (Phase 3 IDX board rosters) exist.
3. **Execute targeted Batch 2 high-impact hub canonicalisation merges (`SYS-321` #681).**
   - Collapse the four verified high-impact split hubs (`Danantara` 119 IDs, `Andi Syamsuddin Arsyad`/`Haji Isam` 18 IDs, `Kementerian ATR/BPN` 16 IDs, truncated `TRIM` legal name) plus documented Batch 2 hub variants (~25 split families) using SYS-117's reversible `entity_merges` + `entity_aliases` tool after `pg_dump` backup.
   - Enforce ADR-034's invariants: zero global single-word person merges, zero Prabowo/Listyo cross-merges, and per-item ADR-035 `judge_panel.py --task merge --prune` verification.
4. **Measure `entity_mentions.event_type` gold precision before client alert use (`SYS-322` #682).**
   - Build `scripts/eval_event_type_precision.py` drawing a frozen-seed stratified sample across all 16 `EVENT_TYPES` and scoring it with ADR-035's two-family `scripts/judge_panel.py` (DeepSeek + GLM on SumoPod, `eval:` spend cap `<= $1.00`).
   - Record per-class precision, overall precision, calibration status, and one-sided 95% Wilson LB in `EXPERIMENTS.md`, and write a frozen eligibility manifest marking any class with Wilson LB `< 0.90` as `browse_only` (prohibited from client-facing alert triggers).
5. **Restore article-page `published_at` extraction and eliminate `:00:00` hour-rounding skew (`SRC-95` #683).**
   - Extend article-detail extraction (`_fetch_news_details` + crawler overrides for `INVESTORID`, `EMITENNEWS`, `OKEZONE`, `DETIK`, `BLOOMBERGTECHNOZ`, `IDNFINANCIALS`, `WARTAEKONOMI`) to parse article-page JSON-LD `datePublished` / `<meta property="article:published_time">` into tz-aware WIB `published_at` whenever the sitemap timestamp is `None` or ends in `:00:00`.
   - Operational budgets: `$0/day` ongoing LLM cost (`<= $1.00` one-time eval spend for `SYS-322`), `0` new resident ML models, `< 50 MB` batch RAM overhead, full compatibility with ADR-005/036/037/040.

## Pre-registered gates (ADR-035)

| Gate ID | Metric | Pass Bar | Sample / Method | Cost | Rollback / Off-switch Trigger |
|---|---|---|---|---|---|
| **P0-1 (`role_text`)** | Schema & write parity | `100%` person roles persisted (`<= 200` chars), `0` extra LLM calls, existing `test_knowledge_extractor.py` green | Unit + `newsaggregator_test` integration (`SYS-319`) | `$0` | Revert write wiring in `knowledge_extractor.py`; nullable column stays harmless |
| **P0-2 (Clean graph)** | Collision & noise leak rate | `0` `LOCATION`, credited-source, initials-only, 9-collision-ticker false links, or guarded KSEI person homonyms | Deterministic unit + read-only corpus audit (`SYS-320`) | `$0` | Fix filter list before any ADR-042..047 nightly job ships |
| **P0-3 (Batch 2 merges)** | Merge precision & reversibility | ADR-034 `>= 0.95` precision (or `0` unpruned wrong merges via `--prune`), `0` Prabowo/Listyo cross-merges, `4` target hubs collapse to `1` ID each | Calibrated `judge_panel.py --task merge` (`SYS-321`) + exact `undo_merges` test | `~$0.10` one-time | Run `merge_entities.undo_merges(batch_id)` immediately |
| **P0-4 (`event_type` gold)** | Per-class & overall precision | One-sided 95% Wilson LB `>= 0.90` required for `alert_eligible`; classes `< 0.90` locked to `browse_only` | Frozen-seed stratified 16-class `judge_panel.py` run (`SYS-322`) | `<= $1.00` one-time | Default all unmeasured/failing classes to `browse_only` |
| **P0-5 (Timestamps)** | Non-null coverage & `:00:00` skew | `>= 90%` non-null `published_at` on `INVESTORID`/`EMITENNEWS`/`OKEZONE`; `< 5%` `:00:00` share on `DETIK`/`BLOOMBERGTECHNOZ`/`IDNFINANCIALS`/`WARTAEKONOMI` | 2 scheduled crawls post-deploy (`run: 2`, `SRC-95`) | `$0` | Exclude failing portal from speed leaderboards (`ADR-043` `timestamp_excluded = true`) |

## Non-goals

- Backfilling historical `entity_mentions.role_text` or `sitemaps.published_at` rows crawled prior to deploy.
- Full ranks 501–2000 long-tail entity canonicalisation or merging `LOCATION` entities.
- Re-prompting or retraining `event_type` extraction if some classes fall below LB `0.90` (they simply remain `browse_only`).
- Bypassing Cloudflare blocks on `TEMPO` (`#205`) or `TIRTO` (`#569`), or adding LLM-extracted typed relations (permanently rejected by ADR-009 G2 `0.567` precision).
- Building IDX board-roster person keys (deferred to Phase 3).

## Consequences

- **User & downstream impact:** Every subsequent ADR (042–047) inherits clean entities, homonym-safe KSEI joins, verified `event_type` gating, accurate publication timestamps on high-IDX portals (`INVESTORID` 32% IDX, `EMITENNEWS` 92% biz), and a growing `role_text` dataset ready for Phase 2 quote/silence-gap detection.
- **Operational load:** One additive nullable column migration, one reversible Batch 2 merge run, one shared Python helper module, one one-time evaluation script, and targeted timestamp parsing in 7 existing crawlers.
- **RAM / cost:** `0 MB` additional web/crawl resident RAM; `$0/day` ongoing LLM cost; `<= $1.10` total one-time `eval:` spend.
- **Reversibility:** High. `role_text` is nullable; `entity_merges` carries exact `undo_merges`; `event_type` manifest is a read-only config file; crawler timestamp parsing falls back to existing sitemap dates.

## Alternatives rejected

- **Skip Phase 0 and filter ad-hoc inside each feature:** Rejected because every graph diagnostic at `78a2ccf` broke on the exact same 9 ticker collisions (`META`, `PSSI`, `TIFA`), split hubs (`Danantara` 119 IDs), and homonyms (`Budi Santoso`), guaranteeing duplicated, drifting heuristics.
- **Backfill `role_text` across all 388k historical articles via LLM:** Rejected because re-extracting 388k articles would exceed the `~$100` SumoPod budget (`~$135+`); accruing `role_text` forward from nightly extraction costs `$0`.
- **Use `subtype='emiten'` as the IDX anchor:** Rejected because LLM-written `subtype` drifts from official `listed_companies` (ADR-009 Decision 2); `entities.ticker IS NOT NULL` is 100% registry-exact.
- **Expose `event_type` in client alerts based on 0.76–0.80 inter-model agreement:** Rejected under ADR-035—inter-model agreement measures consistency, not ground-truth precision, and two pre-ADR-035 features (`SYS-226`, `SYS-228 v1`) failed after shipping without pre-registered gold bars.
- **Use an LLM to clean or merge entity clusters directly:** Rejected per ADR-009 G2 (`0.567` precision) and ADR-034 (registry keys and deterministic rules first, exact undo always).

## Tickets

- `SYS-319` (#679): Persist extracted `persons[].role` into `entity_mentions.role_text`.
- `SYS-320` (#680): Shared clean-graph filter, 9-ticker collision guard, and KSEI person-homonym guard.
- `SYS-321` (#681): Batch 2 high-impact hub canonicalisation merges via reversible `entity_merges`.
- `SYS-322` (#682): Measure `entity_mentions.event_type` gold precision via ADR-035 judge panel.
- `SRC-95` (#683): Restore article-page `published_at` on `INVESTORID`/`EMITENNEWS`/`OKEZONE` and fix `:00:00` hour-rounding skew.
- **Reused existing references:** Tracker `#315`, closed merge/entity tickets `#480`, `#497`, `#502`, `#505`, freshness `#584`, `#603`.

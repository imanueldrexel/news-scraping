# ADR-043: Media reach is measured by conglomerate-deduped story Share of Voice, PR-blast classification, and beat-stratified portal authority

**Status:** proposed (2026-12-19) · **Deciders:** owner, architect, PM · **Tracker:** #708 · **Tickets:** SYS-327 #688, SYS-328 #689 · **Related:** ADR-035, ADR-036, ADR-037, ADR-041, #584, #663

## Context

Traditional Indonesian media monitoring counts raw article clips and multiplies them by arbitrary Advertising Value Equivalency (AVE) rates, which inflates coverage roughly 3× whenever one media conglomerate mirrors the same press release across its sister portals. This ADR replaces clip counts and static 9-portal authority weights with media-conglomerate-deduped story Share of Voice, a MinHash PR-blast classifier, and a nightly beat-stratified first-mover and follower-echo scorecard covering all 38 registered portals. Think of it like counting how many independent households actually heard a rumor rather than counting every time the same house repeated it across three rooms on an intercom.

Verified baseline measurements on `newsaggregator` at `HEAD 78a2ccf` / `51df3f5` (read-only audit across `39` days, `13,160` timestamped multi-outlet events; `events` = `50,774`, `event_members` = `105,987`, `event_members.canonical_sitemap_id` = `2,331` syndicated copies; logged in `EXPERIMENTS.md` `2026-12-19`):
- **Static `SOURCE_AUTHORITY` gap (`newscrawler/core/constants.py:196-206`):** Only `9` portals have hardcoded weights (`BISNIS` `1.0`, `KONTAN` `0.95`, `INVESTORID` `0.90`, `CNBC` `0.85`, `IDXCHANNEL` `0.85`, `KOMPAS` `0.80`, `TEMPO` `0.75`, `DETIK` `0.70`, `ANTARANEWS` `0.70`), of which `BISNIS` and `TEMPO` had `0` runs in the last 30 days (`36` active portals total; `29` portals fall back to flat `0.5`).
- **Beat-stratified first-mover leaders (`>= 2` timestamped outlets):**
  - **Corporate/Earnings (`1,233` events):** `KONTAN` `46.6%` (`166/356`), `DETIK` `39.4%`, `RRI` `38.9%`, `IDNFINANCIALS` `35.0%`, `CNBC` `33.5%`, `ANTARANEWS` `32.7%`.
  - **Market/Commodity** *(excluded from `events` by design in `event_atoms.py:18`; `issuer × WIB day` stand-in, `1,484` groups)*: `KONTAN` `54.4%` (`448/824`), `BLOOMBERGTECHNOZ` `51.9%` (`56/108`), `INEWS` `46.5%`, `ANTARANEWS` `40.0%`, `CNBC` `34.7%`.
  - **Policy/Regulation (`3,018` events):** `ANTARANEWS` `43.3%` (`210/485`), `DETIK` `41.7%`, `CNBC` `36.3%`, `KOMPAS` `34.6%`, `LIPUTAN6` `33.0%`.
  - **Legal/Crime (`2,964` events):** `DETIK` `52.2%` (`506/970`), `ANTARANEWS` `51.6%`, `KOMPAS` `40.8%`, `SUARA` `32.4%`.
- **Directed follower / echo network (`1–120 min`, `773` pairs):** `ANTARANEWS` acts as Indonesia's wire backbone (`→ METROTVNEWS 0.48`, `→ MERDEKA 0.46`, `→ MEDIAINDONESIA 0.44`, `→ VIVA 0.43`). **MNC Media Group behaves as a two-way echo ring** (`INEWS ↔ SINDONEWS` `0.37/0.30` at `~30 min` lag; `INEWS → IDXCHANNEL 0.32`). Exclusivity ranges from `SUARA 66.2%`, `PIKIRANRAKYAT 55.1%`, `DETIK 49.3%`, `CNBC 47.7%`, `KONTAN 45.3%` down to pure aggregators `OKEZONE 14.6%`, `INEWS 15.1%`, `CNN 23.2%`, `LIPUTAN6 23.3%`.
- **Timestamp caveat:** Until `SRC-95` (#683) lands, `INVESTORID`, `EMITENNEWS`, `OKEZONE`, and `TIRTO` have `0%` `published_at`, and trailing-30d `:00:00` hour-rounding skew exceeds the `10%` speed-exclusion guard on `IDNFINANCIALS` (`28.4%`), `DETIK` (`19.7%`), `BLOOMBERGTECHNOZ` (`15.1%`), `PIKIRANRAKYAT` (`11.2%`), `WARTAEKONOMI` (`10.4%`), and `JPNN` (`10.1%`). `SRC-95` targets `< 5%` on the 4 repaired portals, while `> 10%` remains the automatic exclusion guard here.

## Decision

1. **Media-conglomerate group map, story-level Share of Voice, and MinHash PR-blast classifier (`SYS-327` #688).**
   - Commit a versioned, frozen media-conglomerate mapping (`newscrawler/core/reference/media_groups.json`) grouping sister portals under their parent media conglomerates (`MNC`: `INEWS`/`SINDONEWS`/`OKEZONE`/`IDXCHANNEL`; `CT Corp`: `DETIK`/`CNN`/`CNBC`; `KG Media`: `KOMPAS`/`KONTAN`/`TRIBUN`; `Emtek`: `LIPUTAN6`/`MERDEKA`; `B-Universe`: `BERITASATU`/`INVESTORID`; plus independent portals).
   - Compute story-level Share of Voice over canonical ADR-036 `events` after collapsing syndicated copies (`event_members.sitemap_id = event_members.canonical_sitemap_id`), counting **distinct media groups** per story rather than raw articles.
   - Add migration `scripts/migrate_events_origin_kind.sql` adding `origin_kind TEXT CHECK (origin_kind IN ('scoop','wire','pr_blast','organic'))` to `events`.
   - Classify each multi-outlet event nightly at `$0/day` using installed `datasketch` MinHash signatures:
     - `wire`: first timestamped member is `ANTARANEWS` (or `>= 50%` of followers cite/mirror wire text);
     - `pr_blast`: `>= 3` portals spanning `>= 2` distinct media groups publish within `15 min` with pairwise body MinHash Jaccard `>= 0.55` (and not `wire`);
     - `scoop`: single originating portal leads all other distinct media groups by `>= 30 min`;
     - `organic`: all remaining multi-outlet stories.
2. **Nightly beat-stratified first-mover, directed follower echo graph, and empirical 38-portal authority scorecard (`SYS-328` #689).**
   - Add migration `scripts/migrate_outlet_intelligence_stats.sql` creating `outlet_intelligence_stats(as_of DATE, source TEXT, beat TEXT, events_participated INT, first_mover_wins INT, first_mover_rate DOUBLE PRECISION, exclusivity_rate DOUBLE PRECISION, follower_out_edges JSONB, empirical_authority DOUBLE PRECISION, timestamp_excluded BOOLEAN NOT NULL DEFAULT false, PRIMARY KEY (as_of, source, beat))`.
   - Nightly job `scripts/build_outlet_intelligence_stats.py` (slotted in `22:20–01:00` WIB after the `21:00→22:16` extraction/timeline run) computes per-portal, per-beat first-mover win rates, `1–120 min` directed follower echo ratios, exclusivity, and a bounded `[0.0, 1.0]` empirical authority score across all active portals (currently `36/38`; `BISNIS` and `TEMPO` are inactive with `0` rows/30d).
   - **Timestamp-integrity guard:** Any portal with `< 50%` non-null `published_at` coverage in the 30-day window (e.g., `INVESTORID`/`EMITENNEWS`/`OKEZONE` prior to `SRC-95` #683) or `> 10%` `:00:00` hour-rounding skew (`IDNFINANCIALS 28.4%`, `DETIK 19.7%`, `BLOOMBERGTECHNOZ 15.1%`, `PIKIRANRAKYAT 11.2%`, `WARTAEKONOMI 10.4%`, `JPNN 10.1%`) is flagged `timestamp_excluded = true` and excluded from speed leaderboards so missing/rounded timestamps never distort rankings.
   - Expose a lookup helper that returns empirical authority from `outlet_intelligence_stats` for every active portal and falls back **per-portal** deterministically to static `SOURCE_AUTHORITY` (`constants.py:196`, or default neutral weight `1.0` for inactive/unscored portals) when a portal has `0` active rows or the table is empty.
   - **Resource & cost budget:** `$0.00/day` LLM cost (`~$0.10` one-time ADR-035 PR-blast panel eval), `< 200 MB` nightly batch RSS, `< 15 s` runtime in `22:20–01:00` WIB, zero new resident models (`2.43 GB` live web commit, `13.12 GB` free RAM).

## Pre-registered gates (ADR-035)

| Gate ID | Metric | Pass Bar | Sample / Method | Cost | Rollback / Off-switch Trigger |
|---|---|---|---|---|---|
| **G43-1 (SoV dedup)** | Group collapse accuracy | `100%` syndicated copies collapsed; `MNC`/`CT Corp`/`KG Media`/`Emtek`/`B-Universe` sister portals count as `1` group per story | Deterministic unit tests (`SYS-327`) | `$0` | Revert media-group lookup to 1:1 portal fallback |
| **G43-2 (PR-blast)** | `pr_blast` precision | `n=150`: one-sided 95% Wilson LB `>= 0.88` (`<= 11/150` errors, `92.7%`); `0` `ANTARANEWS` wire cascades mislabelled `pr_blast` | Calibrated `judge_panel.py --task pr_blast` (`data/intel_eval/pr_blast_guide.md`, `>= 30` constructed anchors, `>= 10` failing, `agreement >= 0.90`, `kappa >= 0.60`, `>= 3/4` failing recall; `SYS-327`), logged in `EXPERIMENTS.md` | `~$0.10` one-time | Hide `pr_blast` badge if LB `< 0.88`; retain `wire`/`organic` |
| **G43-3 (Timestamp guard)** | Speed-leaderboard integrity | `100%` portals with `< 50%` `published_at` or `> 10%` `:00:00` skew flagged `timestamp_excluded = true` | Unit + read-only `newsaggregator` check (`SYS-328`) | `$0` | Keep excluded portals off leaderboard until `SRC-95` passes `run: 2` (`< 5%` skew) |
| **G43-4 (Active-portal authority)** | Coverage & per-portal fallback | All active portals (currently `36/38`; `BISNIS` & `TEMPO` inactive `0` rows/30d) resolve empirical authority in `[0.0, 1.0]`; per-portal fallback to static `SOURCE_AUTHORITY` / neutral weight `1.0` for inactive portals or empty table | Unit + `newsaggregator_test` integration (`SYS-328`) | `$0` | Switch authority helper flag back to static `SOURCE_AUTHORITY` |

## Non-goals

- Computing Advertising Value Equivalency (AVE) or PR-value rupiah multipliers (hard kill-list).
- Clipping TV, print, radio, or social media (X, TikTok, Instagram, WhatsApp).
- Fixing scraper `published_at` extraction (covered by `SRC-95` #683 in ADR-041).
- Ranking individual journalists by byline (covered by ADR-044).
- Building interactive `<svg>` cascade Gantt or heatmap UIs (deferred to Phase 3).

## Consequences

- **User impact:** IR and corporate communications teams stop reacting to fake 3× volume spikes caused by MNC/CT Corp mirroring, instantly separate paid/distributed PR blasts from genuine scoops, and see which newsrooms actually break stories on their beat.
- **Operational load:** One static JSON map (`media_groups.json`), two additive migrations, and one `< 15 s` nightly analytics script.
- **RAM / cost:** `$0.00/day` ongoing LLM cost; `< 200 MB` batch RSS; `0 MB` web RAM overhead.
- **Reversibility:** Fully additive (`events.origin_kind` nullable, `outlet_intelligence_stats` derived nightly); existing `SOURCE_AUTHORITY` consumers retain deterministic fallback.

## Alternatives rejected

- **Keep raw article clip counts and AVE vanity metrics:** Rejected because Indonesian incumbents (Kazee, Binokular, NoLimit) already sell AVE while failing on syndication deduplication; MNC's `INEWS ↔ SINDONEWS → IDXCHANNEL` echo ring creates false crisis alerts.
- **Use an LLM to classify every event as scoop vs PR blast:** Rejected because `datasketch` MinHash (`>= 0.55`) + `15 min` multi-group burst + `ANTARANEWS` wire check runs in seconds at `$0/day` and is auditable with a single ADR-035 Wilson LB gate.
- **Rank all 38 portals on speed immediately including 0%-timestamp outlets:** Rejected because `INVESTORID`, `EMITENNEWS`, and `OKEZONE` fall back to midnight `posted_at` (`entity_central.py:58`), which would falsely award them 00:00 WIB first-mover wins; `timestamp_excluded` prevents corruption until `SRC-95` (#683) lands.

## Tickets

- `SYS-327` (#688): Media-conglomerate group map, story-level Share of Voice, and MinHash PR-blast classifier.
- `SYS-328` (#689): Nightly beat-stratified first-mover, follower echo graph, and empirical 38-portal authority scorecard.
- **Reused existing references:** `#584` (sitemap freshness), `#663` (portal coverage/quality context), `SRC-95` (#683, timestamp prerequisite).

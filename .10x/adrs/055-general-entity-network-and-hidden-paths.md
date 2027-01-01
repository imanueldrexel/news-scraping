# ADR-055: A general entity network built by a streaming 30-day merge, shielded from list noise, with proof-checked hidden paths at ~300 MB

**Status:** accepted (owner, Item 110, 2026-12-22) · **Tracker:** SYS-345 #718 · **Follow-ups:** SYS-346 / SYS-347 (the `/jaringan` page and its APIs) · **Related:** ADR-034 (v1 co-mentions), ADR-035 (pre-registered gates), ADR-049 (`person_org_affiliations`)

## Context

The v1 co-mention graph (`core/comentions.py`, 90 days, `/entitas` rail) is too small and too noisy for a general network: BMKG weather lists, kelurahan roll-calls and "kaleidoskop" recaps put dozens of places or officials in one article, and each such article mints hundreds of fake edges (Medan-Tanjung Pinang, Aminuddin Ma'ruf-Cipedak, Cipedak-Marulitua Sijabat, Tanjung Pinang-Jawa, KPP Madya Banjarmasin-Silmy Karim). A naive build that keeps every window's pair `Counter` in memory peaked at **3,250 MB**; a `np.unique` over the cumulative array peaked at 432 MB. The read-only probe of 2026-12-22 compared four shield bars on the live DB (v1, soft, soft+, strict): v1 keeps all 5 bridges, **soft+** removes all 5 while keeping the news (strict also drops real stories).

## Decision

1. **Shield A (headline, soft+)** `classify_article` in `core/general_network.py`: weather incl. maritime bulletins (`prakiraan cuaca`, `cuaca hari ini`, `peringatan dini cuaca`, `cuaca ekstrem`, BMKG forecast/alert, `info gempa`, `gempa terkini`, `kondisi perairan`, `cek tinggi gelombang`, `waspada gelombang tinggi`, `(prakiraan|potensi|peringatan) gelombang`, `gelombang (setinggi|hingga) \d`), traffic, flood lists, schedules, refined recaps (`kaleidoskop`, `terpopuler`, `top \d+ berita`, `^\d+ berita`, `daftar lengkap`...). "Perahu Terbalik Dihantam Gelombang Tinggi" and "Raih Penghargaan Top 10 CEO BPR" stay.
2. **Shield B (entities, soft+)**: >= 20 distinct entities; >= 8 LOCATIONs making up >= 50% of the entities; a numeric roll-call headline (`^\d+ (lokasi|wilayah|daerah|...)`) with >= 5 LOCATIONs. The v1 rules stay: `EXCLUDED_EVENT_TYPES` and >= 6 ORGANIZATIONs at >= 60%.
3. **Edges per window**: shared kept articles `n >= 3`, `popcount(outlet bitmask) >= 2`, `NPMI >= 0.20` with marginals over the kept articles of that window, LOCATIONs at >= 5% of the window (`HUB_SHARE`) in no edge. **Mega-hub** = share >= 1% of the window's kept articles, or degree >= P99.9 (only once the graph has >= 1,000 nodes; below that P99.9 is just "the top node"). Louvain (own numpy/scipy implementation, seed 42, canonical labels) runs without mega-hubs; mega-hubs get cluster -1. `person_org_affiliations` rows (`NOT is_former`) add edges between two nodes of the window; `role_label = 'co_mentioned_affiliate'` is skipped: it is derived from the very co-mentions the shields remove (found live: it re-created KPP Madya Banjarmasin-Silmy Karim from 6 shielded OTT-recap articles).
4. **Streaming build** (`scripts/build_general_network.py`): 30-day buckets newest to oldest from `max(posted_at)`, plus a bucket edge at every window edge, so a window is the cumulative state at its edge. Pass 1 (server-side named cursor, `itersize` 5000, read-only session, JIT off) applies the shields and stores per-window marginals (entities with df >= 3) and the shielded `sitemap_id`s; entities that are a hub or below the floor in every window are pruned from pass 2 (exact). Pass 2 forms each bucket's pair keys (`int64 a<<32|b`), reduces them to counts (`int32`) and outlet bitmask (`uint64`) and merges them into the cumulative sorted arrays with `searchsorted` + in-place add/OR + `np.insert` of the new keys. Entity types are one `uint8` per id, not a dict (-90 MB).
5. **Output** `data/general_network/` (gitignored): `<window>.npz` for `1m..12m` (30-day steps), `2y..16y` (365-day steps) and `all` = 28 files, each CSR (`indptr` int64, `dst` int32, `w` float32 = NPMI, `npmi` float16, `n` int32, `outlets` uint8) + nodes (`entity_id` int64, `type` uint8, `cluster` int32, `mega` uint8, `degree` int32, `xy` float32 deterministic spiral layout); `shielded.npz` (sorted `sitemap_id`); `manifest.json` (anchor, rule version, params, outlets, per-window counts, Louvain Q, `peak_mb`). Files are written with a fixed zip timestamp and sorted members, so equal arrays give equal bytes. `--checkpoint DIR` saves pass 1 and the pair state after month 12 and each year; `--resume` continues from the newest one with byte-identical output.
6. **Hidden paths** (`find_path`): lazy loader (None when the npz is absent) with a 3-window LRU; direct A-Z edge -> `direct`; else bidirectional Dijkstra, cost `-ln(max(NPMI, 0.05)) + 0.1 + 0.01*(ln(1+deg u)+ln(1+deg v))`, a mega-hub may be A or Z but never a middle node; Yen k=3 candidates; **Shield C**: per candidate path one batched read-only query (`idx_mentions_entity_posted`, JIT off) fetches each hop's non-shielded articles; every hop needs >= 2 proofs that no other hop shares, else the next candidate; none left -> `no_clean_path`.
7. No ML import (torch, onnxruntime, sentence_transformers, sklearn, transformers), no LLM call, no migration, no new table, no write to Postgres: `open_readonly` is the only place a connection is opened.

## Pre-registered gates (ADR-035)

| Gate | Metric | Bar | Method | Cost | Off-switch |
|---|---|---|---|---|---|
| G55-1 | peak working set of the full build | < 350 MB | `build_general_network.py --report` on the live DB, read-only | $0 | do not schedule the nightly job |
| G55-2 | windows written | 28 | same run | $0 | same |
| G55-3 | v1 noisy bridges in the 12m graph | 0 of 5 | same run, entity names resolved read-only | $0 | tighten shields before shipping SYS-346 |
| G55-4 | 12m Louvain modularity | >= 0.78 | same run | $0 | same |

Measured 2026-12-22 (anchor 2026-12-21, 303,091 kept articles, 2.27 M pairs): peak **306.6 MB**, 215 s, 28 windows, **0 of 5** bridges, 12m Q **0.781** (62,823 nodes, 375,130 edges, 76 mega-hubs). See `EXPERIMENTS.md` 2026-12-22.

## Consequences

- The nightly job (a later ticket) can rebuild everything in ~4 minutes at ~300 MB; the page tickets read only npz files.
- 12m Q clears the bar by 0.001; a different Louvain tie-break could land below 0.78. The seed and the sorted-CSR input make it reproducible, but G55-4 should be re-read whenever the shield rules change.
- Shield C proofs are only as good as `entity_mentions`; a pair whose evidence is one article never becomes a hidden path.

## Addendum, SYS-346 (#719): the reader surface

- `/jaringan` (`templates/jaringan.html`, zero-build `static/jaringan.js`, Canvas 2D) and four JSON APIs: `/api/jaringan/slice`, `/path`, `/expand`, `/entities?q=`. Logic is in `web/jaringan.py` (`JaringanService`); routes are thin.
- Windows load lazily through the SYS-345 `WindowCache` (3-window LRU). Names, the Shield C proof query, headlines and entity search use `PostgresJaringanDB`: sessions opened only through `general_network.open_readonly` (read-only, jit off), a few kept and reused, never a write. `shielded.npz` article ids are dropped from every proof set.
- A slice is the top `limit` (default 400) nodes by degree, with the edges among them and a summary of the 40 biggest clusters of the whole window; `types=P,O,L` and `cluster=` filter it. `/path` returns `hidden_path`, `direct` or `no_clean_path` (HTTP 200 always) with 2 proof headlines per hop; a mega-hub is never a middle node. `/expand` returns up to 12 clean neighbours, never a mega-hub. `/entities` returns [] under 2 characters, else at most 12 people, organisations and places over the whole `entities` table (HUB_SHARE places included, so they can be A or Z).
- Responses are cached 300 s under a key that holds the language: the legend, window labels and messages are chrome, so an `id` answer is never served as `en`. Entity names and headlines are news and carry `"lang": "id"`; the page tags them `lang="id"`.
- Colours are read from CSS tokens through a 1x1 offscreen canvas (oklch and dark mode resolve) and re-probed on a theme change; a ResizeObserver never draws at width 0; the canvas has `touch-action: none`; labels are culled by zoom and degree.
- Gates (pre-registered in the ticket): AC3 cold p95 < 200 ms on slice 1m/12m/all and 20 random A-Z paths, 0 ML modules (`scripts/check_jaringan_p95.py`); AC4 `verify_web.py smoke --lang both` with `/jaringan` as a page kind and a painted-canvas check.
- Navigation links into `/jaringan` are SYS-347.

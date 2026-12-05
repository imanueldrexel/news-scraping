# Entity pages: product decisions (PM, 2026-11-21)

This follows the stop of entity-links at G2 (`entity-links.md`, 2026-11-21 evening).
- Research: `reports/Products built on news entities.md`.
- Measured state, EXPERIMENTS.md 2026-11-21: "Entity coverage and fragmentation outside listed companies" and "How concentrated are person/org mentions?".
- CTO: `../cto/entity-pages.md`.

## Problem
The owner reads Indonesian hard news (politics, economy, law, regional) every day. They want to follow **people, institutions and companies across all ~30 portals**. Today the archive can't answer "what has the news said about X lately, and who keeps appearing with X". The knowledge base has the mentions, but outside listed companies one entity is split into many:
- KPK is 8 entities.
- "DPR RI" (5,602) and "DPR" (3,060) are separate.
- A bare "Prabowo" is ambiguous with "Listyo Sigit Prabowo".
- Only 1,807 aliases exist across 290,000 entities.

## Who uses it
The owner, alone: the same user as the newsletter and Tanya Berita. There are no accounts and no public release.

## Decision (owner, 2026-11-21 late)
- **Build C, done properly:** canonicalise first, then `/entitas` plus group-only Terkait.
- The owner's reviewer gave four points, all accepted:
  1. start smaller than 9,700;
  2. registries before LLM judgement, with every merge logged and reversible;
  3. pre-register the co-mention rail's noise bar;
  4. keep "tokoh terpegah" as a separate decision.

## Evidence
- 15 of 18 shipped entity-news patterns need only mentions and co-mentions. No Indonesian product offers cross-portal entity pages. Individuals use pages and filters, not graphs. Indonesian off-the-shelf linkers reach F1 0.42–0.58.
- **Concentration (measured 2026-11-21):** person and organisation mentions are long-tailed. The top 500 raw entities hold 0.328 of 1.18M mentions, and the top 2000 hold 0.477. Rank 500 has 242 mentions and rank 2000 has 67. So batch 1 is the top 500. They are the names that get looked up, but they are not "most of the mentions". Batch 1 is judged by **page completeness**, not by share of all mentions.
- **Hubs are locations:** only Jakarta (0.39 of articles), Indonesia (0.21), Amerika Serikat (0.059) and Jawa Barat (0.050) appear in ≥ 5% of articles, plus Prabowo (0.096). Prabowo is signal, not noise.

## Scope
| Phase | Build | P | Effort |
|---|---|---|---|
| 1a | **Registry keys for the top 500 persons and organisations** (ranked by mentions, each with ≥ 242). Organisations: ticker (`listed_companies`, already canonical) or KSEI holder record. Government bodies, parties and well-known people: a **Wikidata QID**. Auto-accept a QID only when exactly one candidate of the right kind (human, or organisation) has a label or a multi-word alias equal to the name. Every other candidate goes to the tie queue. Wikidata responses are cached in a file, so the run reproduces. | P0 | 2–3 days |
| 1b | **Merge batch 1.** Candidates come from shared keys (same QID or ticker) and from deterministic rules: "Name (ACR)" ↔ "ACR" ↔ "Name", honorific strip, the "RI" suffix, edit distance ≤ 1 on long names. Only the tie queue goes to the LLM (a 200-pair pilot must reach ≥ 0.95, or the queue goes to the owner). Merges go through SYS-117's tool: dry run, `entity_merges` log, exact undo, pg_dump first. **Single-word names are never merged globally.** A bare "Prabowo" maps to a full name only inside an article that names exactly one matching full name. | P0 | 3–4 days |
| 1c | **Resolve on write:** extraction looks names up in the widened alias table, extending SYS-119 beyond listed companies, so new variants stop appearing nightly. | P0 | 1–2 days |
| 1d | Batch 2 (ranks 501–2000, ≥ 67 mentions), **only if batch 1 passes its hand check.** | P2 | 2–3 days |
| 2 | **`/entitas` page (C):** search, a weekly mention chart, headlines where the entity is in the title or first two paragraphs, and the co-mention rail ("muncul bersama di N artikel", with links). For listed companies it also shows KSEI holders, group and sector. Pages exist for persons and organisations only. Locations appear on the rail, but hubs are excluded. | P1 | 4–6 days |
| 2 | **Group-only Terkait line** (SYS-135 rewritten): for a top story about a KSEI-group company, list the other group members in this week's news. | P1 | ~2 days |
| 3 | Watchlist block in the 5-minute edition; entity-scoped Tanya Berita. | P2 | 2–3 days each |

LLM cost: $0, except the tie queue (estimated at a few dollars, confirmed by its 200-pair pilot). Wikidata is free.

## Pre-registered bars (fixed 2026-11-21, before any result; a change needs the owner and a new ticket)
- **Merges (phase 1):**
  - Merge precision ≥ 0.95 on a 100-merge hand check, sampled weighted by mentions. This is the gate, because a wrong merge is worse than a missed one.
  - 0 Prabowo / Listyo Sigit Prabowo cross-merges on a 50-article spot check.
  - KPK becomes 1 entity.
- **Page completeness (phase 1, reported, gate ≥ 0.85):**
  - Sample 30 entities from the top 500 with seed 20261121.
  - For each, find its variants by name search. Completeness is the canonical id's mentions divided by the canonical id's plus the variants' mentions.
  - The before/after numbers go in EXPERIMENTS.md.
- **Co-mention rail (phase 2):**
  - **Window:** the last 90 days.
  - **Floors:** a pair needs ≥ 3 shared articles and ≥ 2 outlets.
  - **Ranking:** NPMI.
  - **Hub rule:** a LOCATION in ≥ 5% of all articles, recomputed nightly, is excluded. A person or organisation is never excluded for frequency.
  - **Test set:** 25 anchors drawn with seed 20261121 before the rail is built: 10 persons, 10 organisations and 5 listed companies, stratified by mention band. The rail's top 10 for each makes 250 judgements, each "meaningful" or "hub/noise".
  - **PASS:** hub/noise ≤ 20%, i.e. at most 50 of 250.
  - **FAIL:** the rail ships as "same story" links. Do not re-tune the floors and re-judge the same anchors. A re-test needs new anchors and a new ticket.
- **Terkait:** ≥ 0.9 correct on 50 hand-checked lines.
- **Use:** the owner opens at least one entity page a week outside the newsletter, measured from the server log. **Kill rule:** a feature unused for 4 weeks is removed.

## Not building
- Typed relations from news (G2).
- Graph visualisations, GraphRAG, accounts, public release.
- Location pages in v1.
- **"Tokoh terpegah" weekly ranking:** a separate decision, not part of this plan. It turns a personal tool into a publication, which carries reputational risk (a wrong count about a named person is published) as well as product risk.
- Gated behind their own hand checks: a quote tracker, and Wikidata facts beyond the identifier (offices, parties). In this plan Wikidata is used only as a merge key and alias source.

## Risks
- **A wrong merge persists:** registry keys first, single-word names never global, dry run, owner review of the top merges, pg_dump, and exact undo.
- **Wikidata picks the wrong person:** auto-accept only one exact multi-word match of the right kind; everything else goes to the tie queue. Single-word Wikidata aliases are never used as global aliases.
- **Without resolve-on-write,** merges rot nightly.
- **Owner reading time:** about 1 h for phase 1 (100 merges, 50 articles, 30 entities) and about 1 h for phase 2 (250 judgements, 50 lines).

## Status
- 2026-11-21 late: owner aligned on C done properly, with the four review points. ADR-034 accepted.
- **Tickets filed 2026-11-21:**
  - SYS-224 #496 (Wikidata keys)
  - SYS-225 #497 (merge batch 1)
  - SYS-226 #498 (LLM tie-break)
  - SYS-227 #499 (resolve on write)
  - SYS-228 #500 (co-mention table)
  - SYS-133 #310 and SYS-135 #312, rewritten in bounded form (old text in comments)
- **SYS-222 #494 blocks SYS-225:** merge does not repoint `entity_relations`, and 6,863 KSEI rows exist. The owner brought `ksei` rows into its scope (2026-11-21); a KSEI `as_of` collision skips that merge for the owner to decide.
- The stopped entity-links tickets were closed not planned (owner, 2026-11-21): SYS-113, SYS-124..132, SYS-134, SYS-136, OPS-48, SYS-214, SYS-218. Tracker #315 has been rewritten for entity pages.

## 2026-11-21 (night): PM + QA on the dev run's three open decisions (owner answered)
- **SYS-224 fetch: resume now (owner).** Done: 5 foreground passes; accepted 249 / queued 147 / no-candidate 104; handed off (#496, a0672cd).
- **SYS-135 label: "Terkait (satu grup usaha):" (owner).** Landed before QA (4596fdb); tests read the constant.
- **SYS-135 AC4: real replay (owner), but sizing changed the cost.**
  - Measured: about 1 Terkait line per edition (14 lines from 55 top stories, last 14 stored editions).
  - So 50 lines need about 50 replayed days, ~5,000 LLM calls, est. $1.5-3 and 3-4 h. The "under $1" quoted before the answer was too low.
  - Only 29 stored editions exist (about 29 lines at $0).
  - Re-asked with three options: hybrid (stored + ~25 replayed days), full ~50-day replay, or wait for live editions. **No answer yet** (the reply was unreadable); nothing spent.
- **State group:** Danantara's group has 30 listed members and was the most common line in the probe ("BBRI, BMRI, BBNI"). AC4 judges correctness as frozen; the owner also notes "useful?" per line, which does not gate. Many "correct but useless" lines would mean a new ticket, not a re-tuned bar.

## 2026-11-22 (night): rail check result (SYS-228 AC5), explained to the owner
- Built 22:44 on the merged entities (463,895 pairs). Claude labelled the 250 judgements as the owner's delegate: **69 hub/noise, FAIL** (bar ≤ 50).
- The noise is concentrated: 5 of 25 anchors (Reuters 10, Nafan Aji Gusta 9, Barito Pacific 8, Amman 8, Ateng Hartono 7) hold 42 of the 69; 14 anchors have 0 or 1.
- Causes: stock-list / market-wrap articles 22, duplicate entities 13, co-quoted analysts 10, wire attribution 10, statistics-table items 7, one syndicated release 5, venue / own name 2. List + wire alone: 32 (would pass).
- **PM recommendation: keep the strict FAIL.** SYS-133 ships with `ENTITY_RAIL=same_story` (its AC4 builds that mode anyway, so no extra work). The co-mention table keeps building nightly (26 s). A re-test is a new ticket with fresh anchors, and only after (a) article-kind exclusion for list / wrap / wire pieces and (b) SYS-233 plus a duplicate-variant merge. The owner may override to lenient (pass); asked 2026-11-22.

## 2026-11-23: owner overrules "fail → fallback": the rail MUST go on
- Owner: one experiment (one draw of 25 anchors, one rater, one configuration) does not decide the feature. Be ambitious; try hundreds of approaches; research before solving; no tricks on the requirement.
- **What stays:** the bar (≤ 20% hub/noise), the strict labels (the 7 noise kinds of 2026-11-22, to be written as a labelling guide), no re-grading of the same sample until it passes.
- **What changes:** `ENTITY_RAIL=same_story` is a temporary safety net for SYS-133, not the end state. The 69/250 result is recorded as **rail v1 FAIL** and becomes development data.
- Research 1 (EXPERIMENTS.md 2026-11-23): no single per-article signal separates the noise (best AUC 0.707, headline salience); each noise kind needs its own signal.
- **Proposed protocol (awaiting owner):** dev set = the 25 v1 anchors + 2 new dev draws; method search over ~7 families (counting unit, article weighting, article-kind exclusion, mention role, score, floors, top-10 de-duplication / diversity, LLM re-rank), scored by an LLM judge calibrated on the 250 hand labels; the winner confirmed on 5 fresh held-out draws (125 anchors, 1,250 judgements, hand-labelled), pass = pooled ≤ 20% with per-draw spread reported. Cost < $3 LLM.
- Same principle applies to SYS-226 (437 tie pairs parked after one pilot): to be reopened with the same method.

## 2026-11-23: owner decision, credited sources get no co-mention rail
- Owner: **yes**: a news agency or credited outlet gets no co-mention rail and is on no other entity's rail, "otherwise it keeps co-mentioning the story again and again". It stays an entity (the 2026-10-04 rule keeps wire agencies named in a story); its page shows same-story links.
- Correction: on 2026-10-04 the owner excluded the *publishing* outlet, not wire agencies. This is a new rule, not that one.
- **The list is data-defined and frozen before the held-out test:** `data/rail_eval/credited_sources.json`, from `scripts/experiments/probe_credited_sources.py`: share of an organisation's sampled articles that credit it ("dilansir / melansir / mengutip … X") ≥ 0.15, top 600 organisations, 60 articles each.
  - 19 sources: Anadolu (x2), AFP, Reuters, Al Jazeera, The Guardian, X, BBC, Trading Economics, CNN, AP, Stockbit (x2), Axios, IRNA, Xinhua, Bloomberg, WSJ, Forbes.
  - Reviewed once by hand: Logam Mulia (0.15) removed, being Antam's gold brand, not a publisher.
  - Borderline, kept by the owner's reason: Stockbit (credited as a data source), X (credited posts).
  - Institutions score ~0 (DPR, Polri, OJK, BI, KPK all 0.00).
- **Scoring of the final test, declared now:** held-out anchors on the list (Bloomberg ho2, Al Jazeera ho5, Trading Economics ho5) render same-story pages. They are left out of the co-mention noise count and reported separately (3 of 125).

## 2026-11-23 (later): rail v2 held-out test PASS
- 156/1,202 = **0.130** over 5 fresh draws (0.102–0.152 per draw; cluster CI 0.094–0.171), bar 0.20; 1 of 122 anchors under 5 entries.
- SYS-133 ships the **co-mention rail**, built by **SYS-234 #507**, not the same-story fallback; credited sources keep same-story pages.
- Initials-only persons (A, S, M …) are 30 of the 156: **SYS-235 #508** (P2), 1,855 entities / 20,514 mentions.
- Owner spot check of 50 entries ready: `reports/rail_eval/heldout/owner_spot_check.csv` (local).
- Next by the same process: SYS-226's tie-break (437 pairs parked after one pilot).

## 2026-11-23 (late): QA blockers #510 and #511 -- owner decided
- **#511 (SYS-231 AC3):** with arcs off, the Terkait line is shown but not stored. **Released now** (SYS-231 #504 -> `status: ready-for-dev`), and AC3 is not changed.
  - Why: the fix is small, and the bug surfaces on an arcs rollback.
  - Changing AC3 to "arcs on" would carry a bug (the no-carryover rule).
  - It also clears SYS-135's `--check`.
- **#510 (SYS-133 AC5):** a cold first view takes 1.0-3.6 s. **AC5 is kept as cold:** almost every real view is a first view, and the bar is not measured warm. **The release is held until SYS-234 #507 is handed off.**
  - The rail reads are about 68% of the data Prabowo's page reads, and SYS-234 rewrites them.
  - AC5 must be measured on the v2 rail.
  - This is the order originally planned (SYS-234, then SYS-133).
- PM principle: a performance bar is measured on the code that ships, so a perf blocker waits for a rewrite of its own hot path that is already planned.

## 2026-11-25: PM status check -- lane A, ship /entitas first (owner)
- **Decision (owner):** the page ships before the timeline research continues. The Linimasa research (SYS-240/241) measures a section of a page no one can open yet, and its build lane cannot be filed until SYS-133 #310 passes anyway.
- **Released:** SYS-234 #507 (rail v2) and SYS-235 #508 (initials-only persons refused on write and kept off rails), both `status: ready-for-dev`.
- **Order:** SYS-234, then SYS-133 round 2 (#510: AC5 cold p95 < 1 s, measured on the v2 rail), then SYS-235 (both touch the rail read).
- **Success:** `/entitas` live with SYS-133 PASS (cold p95 < 1 s, FAISS not loaded) and SYS-234 AC5 (>= 120 of 122 held-out rails identical to the frozen method).
- **Risk:** if v2 does not bring the cold p95 under 1 s, SYS-133 #510 becomes a performance ticket on the page's own reads (known after SYS-133 r2, not a research question).
- **Residual (not in any ticket):** the 1,855 existing initials-only PERSON entities (S, A, MF, ...) keep their own pages; SYS-235 stops new ones and hides them from rails only. Their cleanup is a separate owner decision (SYS-235 Out of scope).
- **Not changed:** SYS-232 #505 and SYS-233 #506 stay unreleased (needed before the timeline build lane). SYS-240 R2/R3 resume when the machine has memory (R2 was killed for low memory on 11-25, ~470 judge answers cached), then SYS-241.


## 2026-12-01 (PM): rising list build filed as SYS-267 (#559)

**Problem:** the home deck and the `/entitas` default list rank by 7-day raw count, so standing names fill them (owner wants a *rising* list, replacing it).
**Evidence:** SYS-265 #557 QA PASS: burst vs prior 28 days, floor 20, one name per story; raw top 10 shared 0-1 names, p95 381 ms (ADR-039, EXPERIMENTS 2026-12-01).
**Filed:** SYS-267 #559, P2, `area: web`, NOT released (no `status:` label; the owner released only SYS-266 today). ACs: unit (eligibility, dedupe, no all-time fallback, score parity), integration (seeded ranking, floor, `as_of` exclusive, jit off), live shipped-code check (<= 2 shared with raw, cluster <= 2, p95 < 500 ms), live page p95 < 1 s with no FAISS, unit copy/no-`| safe`.
**Heading:** "Naik daun pekan ini" is a default in one `web_copy` constant; the owner may reword it.
**Out of scope:** score/floor/window changes, second strip, per-topic lists, growth labels, extraction/merging/rail/layout.
**Risk:** the shared-article dedupe can chain unrelated names (QA N2 on SYS-265: it hides names, never adds one); a thin week returns an empty list and the section hides.

## 2026-12-02 (PM): SYS-267 (#559) released, `status: ready-for-dev`
**Owner:** released it ("release the SYS-267"). Problem, evidence and scope unchanged from the 2026-12-01 section; ADR-039 set to accepted (SYS-265 QA PASS).
**Readiness check:** `rising`, `rising_score`, `EntityStore.rising_entities` and `--shipped`/`--lists` did not exist; AC3 and AC4 named the two flags without saying dev adds them. Added one sentence to each AC on #559 (no criterion changed). Reusable pieces: `probe_rising_entities.py` (`rising_sql`, `burst`, `cluster`), `entity_pages._eligible`, `comentions._contained`.
**Priority:** P2, independent web lane; behind SYS-269 round 2 and SYS-266/SYS-260 only if dev is single-threaded. Queue at 4 ready-for-qa (< 6), so dev may start.
**Success:** AC3 (<= 2 names shared with raw top 10 on 4 snapshots; <= 2 per cluster; p95 < 500 ms) and AC4 (page p95 < 1000 ms, no FAISS).
**Risk:** a thin week returns `[]` and the section hides (accepted); chained dedupe hides names, never adds one.


## 2026-12-05 (PM): `/entitas` Timeline-first UI revamp filed as SYS-279..SYS-282
**Problem:** `/entitas` and `/entitas/{id}` were built before `Linimasa` (SYS-262): the 26-week chart takes the top fold above Linimasa, 1-angle moments sit behind a `<details>` click-wall, KSEI facts sit in separate bottom cards, and `/entitas` lacks `Tokoh`/`Lembaga` filters and ticker pills.
**Baseline:** Approved static mockup [2026-12-05-entitas-timeline-mockup.html](../../specs/2026-12-05-entitas-timeline-mockup.html) (both pages, 2-column editorial dossier on `/entitas/{id}`, no schema/SQL migrations).
**Filed (4 biteable chunks, `enhancement`, `area: web`, unreleased awaiting owner):**
1. **SYS-279 (#588):** `/entitas` directory & search revamp (`jenis` filter chips `Semua`/`Tokoh`/`Lembaga`, ticker pills, results count, Timeline-aware hero copy).
2. **SYS-280 (#589):** `/entitas/{id}` 2-column editorial dossier shell (`.entity-dossier`) and upgraded masthead (breadcrumb, kind/ticker/sector pills, section jump links, graceful fallback when Linimasa is off/empty).
3. **SYS-281 (#590):** `Linimasa` visual revamp (vertical timeline spine, non-duplicating `<li class="timeline-month">` dividers inside `<ol class="timeline-list">`, direct inline link for 1-angle moments, `check_timeline_p95.py` < 1 s live check). Depends on **SYS-280**.
4. **SYS-282 (#591):** Context rail polish (26-week axis labels + `data-readout` hover/focus in `page.js`, co-mention count pills preserving `ENTITY_COMENTION`, consolidated `#ksei-section` card with proportional holder bars). Depends on **SYS-280**.
**Build order & guardrails:** `SYS-279` and `SYS-280` are independent; `SYS-281` and `SYS-282` follow `SYS-280`. Keep `<li class="timeline-month">` inside `<ol class="timeline-list">` for SYS-262 keyset regex continuity, preserve `ENTITY_COMENTION` for SYS-133 AC2, and add zero extra masthead SQL queries.

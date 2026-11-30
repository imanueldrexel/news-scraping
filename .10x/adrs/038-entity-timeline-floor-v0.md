# ADR-038: Floor timeline (Linimasa v0): nightly copy-group rows per entity, key-day selection, no LLM

**Status:** proposed (architect, 2026-11-30; awaits owner and CTO) · **Deciders:** owner, CTO, architect, PM · **Tickets:** to be filed by PM (outline at the end) · **Supersedes nothing:** ADR-036's atoms, judge and `events` store stay planned but unbuilt; the frame arm is closed (SYS-255, SYS-258).

**Status update (2026-11-30, later):** withdrawn on the owner's direction ("I like ADR-036 more, and it is already good enough"). The floor is the degenerate case of ADR-036 (a zero-budget night leaves over-split atoms, which are copy groups plus vetoes), so building both would build the same rows twice. Its reusable parts move into ADR-036's build tickets: the shared central rule (`core/entity_central.py`, parity with `timeline_eval.load_rows`) and the salience module. No floor ticket is filed.

## Context
- The owner wants a person's or organisation's page to show history back to the archive's start, never a mixed-up row. The frame unit failed twice (EXPERIMENTS 2026-11-29 SYS-255, 2026-11-30 SYS-258), so the interim page is the **floor** (owner, 2026-11-30): rows are syndication copy groups of the entity's central articles after `evorg2`. Measured on the dev window (SYS-256): 93/94 multi-article rows pure (Wilson LB 0.954), 2.3% of central articles in a multi-article row, ~210 rows per month for a top entity and ~9 for a tail one.
- Measured on production today: `entity_mentions` holds 2,497,325 rows over 273,086 articles from 2014-08-28 to 2026-11-30; 8,301 persons/organisations have >= 20 mentions, 696 have >= 200; the top one (Prabowo Subianto) has 29,105. Daily corpus volume is 1,500-4,000 articles.
- `/entitas` must stay under 1 s p95 cold (#510): no clustering, MinHash or model at request time. The page already lists the latest 20 headlines by a central rule (`entity_pages._headlines`: name in the headline or the L1 chunk text); the research lane's rule (`timeline_eval.load_rows`) is name in the headline or the first two paragraphs, so the build must pin one definition.

## Decision
1. **Rows are copy groups.** One row per syndication group (`core/syndication.collapse`, rule `minhash`, earliest copy canonical) of the entity's central articles that survive `evorg2` (`event_atoms.filter_evorg2`). A row shows the canonical headline, its day, `n_articles` and `n_outlets` of the group. No judge, no label, no LLM anywhere in v0; nightly LLM spend is $0.
2. **One central rule.** `core/entity_central.py` owns `_names_pattern` and the lead rule (headline or the first two paragraphs of `articles.extracted_text`); `web/entity_pages.py` and the build both import it. The build reads leads from `articles`, not the L1 chunk join. A parity check pins it to the research lane's `load_rows` (100% on dev A's 30 entities) and reports, without gating, how often the page's L1-text rule differs.
3. **Storage: one thin table built nightly**, the `entity_comentions` pattern, not the full `events` store.
   - `entity_timeline_rows(entity_id, canonical_sitemap_id, day DATE, n_articles, n_outlets, salience REAL, shown BOOLEAN, built_at)`, PK `(entity_id, canonical_sitemap_id)`, FKs to `entities` ON DELETE CASCADE, partial index `(entity_id, day DESC, canonical_sitemap_id DESC) WHERE shown`. Members of a group are not stored (the page links the canonical article only).
   - Built for the persons/organisations with >= 20 mentions (8,301 today). All rows are kept, `shown` marks the selection, so a later "show all" or a changed rule needs no recompute of grouping. Row count is an estimate (the central share was 48.5% on the dev draw, SYS-250): about 1.2M rows, to be measured by the history run.
   - Why not `events` now: `event_members`, `event_pair_verdicts` and `entity_events` have no tenant until a grouping method passes (E4). A later story column is an `ALTER TABLE ADD COLUMN`.
4. **Build: `scripts/build_timeline_floor.py`**, run by `scripts/run_scheduled_extraction.py` after `build_comentions`, in its own process, one `crawl_log` row `task='timeline_floor'`, a Telegram line, exit 1 on failure. SQL and Python only: no model, no FAISS, so the run lock and the SYS-53/56 machinery do not apply.
   - **Day-window rebuild:** read the articles of the last 3 days, delete each touched entity's rows with `day >= window start`, rebuild them with the previous day's rows as context for copy groups (a group spans <= 24 h), then recompute `salience` and `shown` for the touched entities' whole history (the burst baseline and the percentile need it). Idempotent: two runs on the same data give the same rows.
   - **History:** the same code with `--since YYYY-MM-DD`, chunked by month, run once under owner-approved timing.
   - A failed run leaves the previous rows and the `crawl_log` row says why. The page keeps serving them.
5. **Salience v0 (pure, `core/timeline_floor.py`).** The research report's formula (`reports/Entity timeline event salience.md`) with the terms a floor can compute: `S = ln(1+V) * F_div * F_burst`.
   - `V = sum over outlets of min(n_o, 3)` for the group's copies; `F_div = D_eff / (D_eff + 1)`.
   - `F_burst = 1 + ln(1 + B)`, with `B = max(0, r*ln 2 + (d - r) * ln((1 - 2p)/(1 - p)))` (the binomial ratio, closed form: the coefficients cancel), `r` the entity's rows that day, `d` the corpus's articles that day, `p = (r28 + alpha*p_global)/(d28 + alpha)` the shrunk trailing-28-day share excluding the day +-1, `alpha = 2000`. Guard `2p < 1`.
   - Dropped for v0: the retrospective term (`F_ret = 1`) and the coverage gates (outlets >= 2): 97.7% of rows are singletons, so a gate would empty the page.
   - **These constants are proposals from the report, none measured.** The v0 ticket claims determinism and a bounded display, not ranking quality.
6. **Selection: key days.** `shown` = at most one row per entity per day (highest S; ties: more outlets, more articles, earliest publication, lowest id), then per ISO week the top 3, plus every row with S >= the entity's 90th percentile, capped at 12 per calendar month. An entity with fewer than 20 rows gets no block. **The honest limit:** among singletons of one day the pick is a deterministic tie-break, not "the most important story of the day"; the page copy must not claim importance.
7. **Read path.** `EntityStore.timeline(entity_id, before_day, limit)`: one SELECT on the partial index joined to `sitemaps` for headline, link and source by primary key; keyset pagination (`day`, `canonical_sitemap_id`), 20 rows per request through htmx ("muat lebih"). No `| safe`, every reader string in `core/web_copy.py`. No row, an unbuilt table or a failed read hides the block and the rest of the page renders.

## Alternatives considered
| Option | Why not |
|---|---|
| Compute rows at request time | MinHash needs bodies; a top entity has thousands of central articles; the 1 s p95 is lost. |
| The full `events` store and the ADR-036 pipeline now | Its judge and merge tables serve a grouping method that has not passed; v0 would carry unused schema. |
| Show every row | ~210 rows a month for a top entity is the headline list the owner called a non-timeline. |
| Rank by count of copies only | 97.7% are singletons: a tie almost everywhere; the burst term is what separates days. |

## Consequences
- Cost: $0 LLM; the live purity check is the panel on <= 100 rows (SYS-256 spent $0.012 on 94). New storage ~1.2M rows (estimate); nightly time and the history run time are unmeasured, so the build ticket has a `live:` run that records them.
- The product is a ranked key-days history with copy groups. A story or moment page is E4's question, not v0's.
- Reversible: the table and block can be dropped without touching other tables.

## Review triggers
- The history run's row count or time is more than 2x the estimate: re-cut which entities are built.
- The production purity check misses LB 0.90: groups go to single-article rows only until the cause is found.
- The owner does not open the block weekly for 4 weeks: kill rule (PM).

## Ticket outline (PM files; two tickets, each within 5 ACs)
**A. Build (P1):** (1) unit: `timeline_floor` salience and selection (one per day, week top 3, p90, cap 12 per month, tie-break, `2p >= 1` guard); (2) live script: `entity_central` agrees with `timeline_eval.load_rows` on dev A's 30 entities, 100%, and `entity_pages` imports it; (3) integration: migration applies, the build is idempotent, a late copy joins its group, a failed run keeps the old rows and writes `crawl_log`; (4) `run: 3`: three nightly runs complete, with runtime and row counts recorded; history run timing recorded.
**B. Page (P1, after A):** (1) unit: `EntityStore.timeline`, keyset pagination, empty or unbuilt table hides the block, no `| safe`, copy in `web_copy`; (2) live script: cold p95 < 1 s over 50 requests for a top, a mid and a tail entity, with no model call; (3) live: the frozen `moment` panel on >= 58 (up to 100) production multi-article rows, one-sided Wilson 95% LB >= 0.90, spend <= $0.25, UNDERPOWERED below 58; (4) unit: the block's wording makes no importance claim.

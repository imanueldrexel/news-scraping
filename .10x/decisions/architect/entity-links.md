# Entity links: architecture (Principal Architect, 2026-11-16)

ADR-009 (Accepted 2026-11-16) · spec `.10x/specs/2026-10-11-entity-links-design.md` · review `.10x/reviews/2026-11-16-entity-links-review.md`.
Where this file and the spec differ, this file holds (ADR-009, accepted). One exception: the link queue is the spec's, every article with two or more organisations or people (owner's D1).

## Components
```
 IDX list CSV ─► listed_companies + listed_company_aliases ──┐
                                                             ▼
 entities / entity_mentions ─► entity_resolution (pure) ─► merge tool ─► entity_merges
                                       ▲                          (one entity per ticker)
 extract_knowledge ────────────────────┘ (same module at extraction time)

 KSEI file ─► ingest ─► entity_relations(source='ksei') ─┐
 articles ─► extract_links ─► entity_relations(source='news') ─┤
                                                         ▼
                                   entity_links (materialised view)  ─► link_graph (groups, paths; pure)
 entity_mentions ─► entity_comention_weekly ─────────────────────┐
 owner's price DB ─► PriceSource (read-only) ────────────────────┤
                                                                 ▼
                                      signal_engine + detectors ─► link_signals ─► outcome job
                                                                 ▼
                                     /entitas   /sinyal   newsletter Terkait / Efek berantai
```

## Module layout
Follows the existing layering: pure rules in `core/`, SQL in `infrastructure/datasource`, tasks dispatched by `CrawlerAPI`, one-off tools in `scripts/`.

| Module | Role | Depends on |
|---|---|---|
| `core/entity_resolution.py` | `normalise_org(name)`, `resolve(name, ticker, anchors) -> Resolution(tier, ticker)`; the tier table. Pure. Imported by the merge tool, `KnowledgeExtractor` and the KSEI ingest | nothing |
| `core/reference/idx_listed_companies.csv`, `listed_company_aliases.csv` | committed reference data, with a header comment naming the source and download date | n/a |
| `core/link_extractor.py` | prompt, `parse_links`, `validate_link` (pure) and `LinkExtractor.extract_all()` (queue loop, mirrors `KnowledgeExtractor`) | `ExtractionProvider`, `peak_hours`, a links datasource |
| `core/link_graph.py` | `build_groups(edges)`, `split_giant(component)`, `paths(a, edges, max_steps)`. Pure | nothing |
| `core/price_source.py` | `PriceSource` protocol, `FakePriceSource`, `LakePriceSource` (Springboard parquet lake, files only read; 2026-11-18) | a parquet reader (DuckDB or pyarrow), `PRICE_LAKE_DIR` |
| `core/signal_engine.py` | returns, `sigma60`, `big_move`, `not_reacted`, `align_to_trading_day`, triggers, flags, percentile ranking, top-5 cut. Pure functions over bars and rows | `price_source` types |
| `core/signal_detectors.py` | `group_divergence`, `second_order`, `rising_attention`; each `(day, triggers, graph, bars) -> [Candidate]` | `signal_engine`, `link_graph` |
| `core/signal_gate.py` | event aggregation, matched baseline, event bootstrap, binomial direction test. Pure | NumPy |
| `infrastructure/datasource/dataflow/write/sqlalchemy/links_table.py` | SQLAlchemy models for the new tables, kept in sync with the SQL by hand (as `knowledge_table.py`) | `Base` |
| `infrastructure/datasource/.../links_datasource.py` | queue query, relation inserts, view refresh, co-mention build, signal rows | SQLAlchemy client |
| `web/routes_entities.py`, `web/routes_signals.py` | read-only routes | datasource, `web_copy` |

**Composition:** the link, signal and outcome tasks get their own small composition root (SQLAlchemy client + provider + price source). They must not go through `init_crawler()`, which loads e5-large and both FAISS indexes (the DBT-74 lesson). None of them writes FAISS, so the run-lock test for FAISS writers does not apply; the merge tool takes the run lock because it must not overlap `extract_knowledge`.

## Data model
Three additive migrations, registered in `scripts/migrate.py` and the CLAUDE.md list.

### A1 (M1): `migrate_entity_links_a1.sql`
```sql
-- SYS-114 ships its own one-column migration first:
--   ALTER TABLE sitemaps ADD COLUMN published_at timestamptz;

CREATE TABLE listed_companies (
  ticker         text PRIMARY KEY CHECK (ticker ~ '^[A-Z]{4}$'),
  legal_name     text NOT NULL,
  sector         text,
  listing_date   date,
  delisting_date date,
  refreshed_at   timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE listed_company_aliases (
  normalized_alias text PRIMARY KEY,           -- one alias, one company
  alias            text NOT NULL,
  ticker           text NOT NULL REFERENCES listed_companies(ticker),
  kind             text NOT NULL CHECK (kind IN ('legal','ticker','short'))
);
CREATE TABLE entity_merges (
  merge_id           bigserial PRIMARY KEY,
  batch_id           text NOT NULL,            -- one --apply run
  survivor_id        bigint NOT NULL REFERENCES entities(entity_id),
  merged_entity      jsonb NOT NULL,           -- the merged-away entities row, whole
  repointed_mentions bigint[] NOT NULL,
  deleted_mentions   jsonb NOT NULL,           -- whole rows deleted as duplicates
  aliases_added      bigint[] NOT NULL,
  survivor_before    jsonb NOT NULL,           -- ticker, counts, first/last seen
  applied_at         timestamptz NOT NULL DEFAULT now(),
  undone_at          timestamptz
);
CREATE TABLE entity_ticker_removals (            -- tier 3, undoable too
  entity_id  bigint NOT NULL REFERENCES entities(entity_id),
  batch_id   text NOT NULL,
  old_ticker text NOT NULL,
  applied_at timestamptz NOT NULL DEFAULT now(),
  undone_at  timestamptz
);
CREATE TABLE entity_relations (
  relation_id    bigserial PRIMARY KEY,
  subject_id     bigint NOT NULL REFERENCES entities(entity_id),
  object_id      bigint NOT NULL REFERENCES entities(entity_id),
  relation_type  text NOT NULL,
  source         text NOT NULL CHECK (source IN ('news','ksei')),
  state          text NOT NULL DEFAULT 'berjalan' CHECK (state IN ('berjalan','rencana','berakhir')),
  sitemap_id     bigint REFERENCES sitemaps(sitemap_id),   -- news
  evidence       text,                                      -- news
  evidence_norm  text,                                      -- news: casefold, collapsed spaces
  stake_pct      numeric(7,4),                              -- ksei
  as_of          date,                                      -- ksei
  holder_kind    text,                                      -- ksei: 'holder' | 'custodian'
  model          text,
  created_at     timestamptz NOT NULL DEFAULT now(),
  CHECK (subject_id <> object_id)
);
CREATE UNIQUE INDEX entity_relations_news_uq ON entity_relations (subject_id, object_id, relation_type, sitemap_id) WHERE source = 'news';
CREATE UNIQUE INDEX entity_relations_ksei_uq ON entity_relations (subject_id, object_id, as_of) WHERE source = 'ksei';
CREATE INDEX entity_relations_object_idx ON entity_relations (object_id);
```
Batch B (after the merge is applied): `CREATE UNIQUE INDEX entities_ticker_uq ON entities (ticker) WHERE ticker IS NOT NULL;`

### A2 (M2): `migrate_entity_links_a2.sql`
```sql
ALTER TABLE articles ADD COLUMN links_extracted integer NOT NULL DEFAULT 0;   -- int, as knowledge_extracted
ALTER TABLE articles ADD COLUMN links_extract_attempts integer NOT NULL DEFAULT 0;
ALTER TABLE articles ADD COLUMN last_link_error text;
CREATE MATERIALIZED VIEW entity_links AS
SELECT subject_id, object_id, relation_type,
       count(DISTINCT evidence_norm) FILTER (WHERE source='news' AND state='berjalan') AS evidence_count,
       count(DISTINCT s.sources)     FILTER (WHERE source='news' AND state='berjalan') AS outlet_count,
       bool_or(source='ksei' AND holder_kind='holder') AS has_ksei,
       min(coalesce(as_of, to_date(s.posted_at::text,'YYYYMMDD'))) AS first_seen,
       max(coalesce(as_of, to_date(s.posted_at::text,'YYYYMMDD'))) AS last_seen,
       (array_agg(stake_pct ORDER BY as_of DESC NULLS LAST))[1] AS stake_pct
FROM entity_relations r LEFT JOIN sitemaps s USING (sitemap_id)
GROUP BY 1,2,3;
CREATE UNIQUE INDEX entity_links_pk ON entity_links (subject_id, object_id, relation_type);  -- allows REFRESH CONCURRENTLY
```
`articles.links_extracted` is an integer on purpose: `knowledge_extracted` is an integer, and bool/int drift between the SQL and the model has caused outages here before.
Well-backed (a SQL predicate, defined once in the datasource): `has_ksei OR evidence_count >= 2`, and `last_seen >= current_date - 365`.

### A3 (when the signal core is built): `migrate_entity_links_a3.sql`
```sql
CREATE TABLE link_signals (
  signal_id       bigserial PRIMARY KEY,
  trading_day     date NOT NULL,
  detector        text NOT NULL,
  trigger_entity  bigint NOT NULL REFERENCES entities(entity_id),
  candidate_entity bigint NOT NULL REFERENCES entities(entity_id),
  ticker          text NOT NULL,
  path            jsonb NOT NULL,      -- [{type, relation_ids}]
  score           double precision NOT NULL,
  percentile      double precision,
  flags           text[] NOT NULL DEFAULT '{}',
  direction_hint  smallint,            -- -1, 0, +1
  price_snapshot  jsonb NOT NULL,      -- every bar the decision read
  engine_version  text NOT NULL,       -- thresholds in force
  ret_1d double precision, ret_5d double precision, ret_20d double precision, ret_60d double precision,
  base_1d double precision, base_5d double precision, base_20d double precision, base_60d double precision,
  created_at      timestamptz NOT NULL DEFAULT now(),
  UNIQUE (trading_day, detector, trigger_entity, candidate_entity)
);
CREATE TABLE entity_comention_weekly (
  entity_a bigint NOT NULL, entity_b bigint NOT NULL,   -- a < b, at least one listed
  iso_week text NOT NULL,                                -- 'IYYY-IW'
  weight   double precision NOT NULL,                    -- sum of 1/(k-1)
  articles integer NOT NULL,
  PRIMARY KEY (entity_a, entity_b, iso_week)
);
```
The baseline return is stored next to each outcome (`base_*`) at fill time, so the gate report never has to rebuild a random draw. `engine_version` lets a threshold change start a new series instead of mixing two.

## Entity resolution rule (one function, three callers)
Input: a raw organisation name and the model's ticker, plus the anchors (`listed_companies`, `listed_company_aliases`).
1. `n = normalise_org(name)`: casefold; drop `PT`, `PT.`, `Tbk`, `Tbk.`, `(Persero)`, `Persero`, `(Perseroan)`; drop a parenthesised part that is a ticker or an alias of the same company; strip punctuation; collapse spaces.
2. **Tier 1:** `n` is an alias → that ticker.
3. **Tier 2:** `n` = alias + one closed branch word + anything (`cabang`, `kcp`, `kcu`, `kantor`, `unit`, `region`, `regional`, `kanwil`, `wilayah`) → that ticker. Also the reversed form `kantor kcp <alias> …` for the listed branch words.
4. **Tier 3:** otherwise no ticker, whatever the model wrote.
5. An alias never resolves to two tickers (primary key).

Cases that must stay in the tests: `PT Bank BCA Syariah` → no ticker; `Pertamina MOR V` with model ticker PGAS → no ticker; `Bank Syariah Indonesia` with model ticker `BSI` → BRIS only if the alias exists; `Garuda Indonesia` with no model ticker → GIAA; `BRI Cabang Sumbawa` → BBRI; `BRI Medan` → no ticker; INDF ≠ ICBP.

## Signal definitions (unchanged from the spec unless marked)
- Daily market-adjusted return `r = stock − IHSG`; `sigma60` over the previous 60 trading days; big move `|r| ≥ 2.5·sigma60`; not reacted `|r| < sigma60`.
- Alignment: `published_at` after 16:00 WIB → next trading day; null → the article counts for its date's trading day and the next.
- Trigger, flags, scores, top 5 with at most 2 per detector: as the spec.
- **Changed:** outcome windows start at the next trading day's open when the price DB has opens, else at the signal day's close with the report saying so.
- **Changed:** the baseline for a signal is drawn at fill time from same-sector, same-day, unflagged, not-reacted listed companies (all of them, averaged; not a random sample).
- **Changed:** co-mention weight 1/(k−1); articles with more than 10 listed companies are skipped.

## Gate computation (`core/signal_gate.py`)
1. Keep unflagged signals of one detector with a matured primary window.
2. Group by trigger event (trigger entity, trading day); an event's value is the mean of its candidates' `|ret_w|`, its baseline the mean of their `base_w` in absolute terms.
3. Statistic: mean event value / mean event baseline. Pass needs ≥ 1.2, events ≥ 50, and a one-sided bootstrap over events (10,000 resamples, fixed seed) with p < 0.0125.
4. Direction: over events with a hint, the share whose mean signed return has the hint's sign; one-sided binomial against 0.5, p < 0.05.
5. The report prints the non-primary windows and the top-5 cut without a verdict.

## Failure modes
As the spec, plus:
- **Alias file maps one alias to two tickers:** the loader refuses the whole file.
- **Merge interrupted:** each merge group is one transaction; `batch_id` lets `--undo-batch` reverse a partial run.
- **View refresh while the web reads:** `REFRESH MATERIALIZED VIEW CONCURRENTLY` (the unique index exists for this).
- **Signal day missed (host asleep):** the signal task takes `--day`; the scheduler runs "every trading day since the last recorded one", so a gap is filled on the next run and its price snapshot is still the historical bars.
- **Price history revised (a new adjustment):** signals keep their snapshot; the outcome filler reads current bars, and the report flags a signal whose snapshot close differs from the current adjusted close by more than 1%.

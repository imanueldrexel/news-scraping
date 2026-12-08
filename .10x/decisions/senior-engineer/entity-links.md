# Entity links: implementation notes and M1 ticket drafts (Senior Engineer, 2026-11-16)

ADR-009 (Accepted 2026-11-16) · architecture `../architect/entity-links.md` · plan `../engineering-manager/entity-links.md`.
The drafts below are the bounded form (OPS-50) the M1 tickets take now that the owner has answered D1–D8 (2026-11-16). They are drafts: the frozen criteria are whatever the issue says when `scripts/ticket.py init` runs.

## What exists today (read 2026-11-16)
- `core/entity_normalizer.py`: 27 lines. `normalize` lowercases, strips punctuation, collapses spaces. No `PT`/`Tbk` stripping, no anchor.
- `core/knowledge_extractor.py`: `_resolve_or_upsert(name, type, subtype, ticker, session)` resolves by alias map then upserts by normalised name; `ticker=org.get("ticker")` is stored as the model wrote it; `_infer_subtype` sets `emiten` whenever a ticker is present.
- `entities`: no unique constraint on ticker; `entity_aliases.normalized_alias` is unique; 125 alias rows.
- `sitemaps.posted_at` is an int; `news:publication_date`'s time is parsed and dropped in the crawler's `_scrape`.
- `articles.knowledge_extracted` is an integer flag.

## M1 drafts

### SYS-114: store the publication timestamp
- **Approach:** a pure `parse_published_at(value) -> Optional[datetime]` beside the existing date parsing: returns an aware datetime only when the value carries a time; an offset is honoured, none means WIB. `SitemapDTO.published_at`; `save_sitemaps` writes it on insert and fills it on conflict only when the stored value is null (the dedup key stays the link, SYS-29). One-column migration `migrate_sitemaps_published_at.sql`.
- AC1 [unit]: Given `2026-11-16T15:59:00+07:00`, `2026-11-16T09:10:00Z`, `2026-11-16 16:01:00` and `2026-11-16`, when parsed, then the first three are aware datetimes equal to 15:59, 16:10 and 16:01 WIB and the last is None.
- AC2 [integration]: Given a sitemap saved with a timestamp, when the same link is saved again with a different date, then one row exists, `published_at` is the first value and `posted_at` is unchanged.
- AC3 [integration]: Given the migration applied, when a `SitemapsTable` row is inserted and read through the model, then `published_at` round-trips with its offset.
- AC4 [run: 1]: After one scheduled crawl, the per-source share of rows with non-null `published_at` is posted; a source whose sitemap carries a time has ≥ 95%.
- **Verify:** `venv\Scripts\python.exe -m pytest tests/unit/test_sys114_acceptance.py tests/integration/test_sys114_acceptance.py -q`
- **Out of scope:** backfilling old rows; reading `article:published_time` from the article page (a follow-up only if AC4 shows large sources without a time); changing `posted_at`.

### SYS-115 #292 (A1): migration A1
- **Approach:** the DDL in the architecture file; models in `links_table.py`; registered in `scripts/migrate.py` `MIGRATIONS` and CLAUDE.md.
- AC1 [integration]: Given a DB at the previous migration, when `apply_pending` runs twice, then the five tables exist and the second run applies nothing.
- AC2 [integration]: Given each new table, when one row is inserted and read through its SQLAlchemy model, then every column round-trips.
- AC3 [integration]: Given `entity_relations`, when a row with `subject_id = object_id`, or a second news row with the same subject, object, type and sitemap, is inserted, then Postgres refuses it.
- AC4 [owner]: After a `backup_db.py` dump, the owner's approval comment precedes the production run, and `schema_migrations` on `newsaggregator` lists the file.
- **Verify:** `venv\Scripts\python.exe -m pytest tests/integration/test_sys115_acceptance.py -q`
- **Out of scope:** the unique ticker index; link-job columns; signal tables.

### SYS-116: listed companies and aliases
- **Approach:** two committed CSVs; `scripts/load_listed_companies.py` validates then upserts both in one transaction and prints added / delisted / renamed. `scripts/experiments/seed_listed_aliases.py` proposes aliases: for each listed ticker, entity names in today's ticker group with ≥ 5 mentions whose normalised form is not already the legal name, written to a review CSV with mention counts. The owner's kept rows become `listed_company_aliases.csv`.
- AC1 [unit]: Given an alias file where one normalised alias maps to two tickers, or a ticker that is not in the company file, when loaded, then the loader raises and writes nothing.
- AC2 [integration]: Given the CSVs loaded twice with one legal name changed in between, then row counts equal the CSV's and the report names the rename.
- AC3 [unit]: Given the committed CSVs, then every company has a `legal` and a `ticker` alias, and the aliases `bri`, `bca`, `antam`, `pgn`, `garuda indonesia` resolve to BBRI, BBCA, ANTM, PGAS, GIAA.
- AC4 [owner]: The alias seed review CSV is attached and the owner's kept/dropped column is filled before the file is committed.
- **Verify:** `venv\Scripts\python.exe -m pytest tests/unit/test_sys116_acceptance.py tests/integration/test_sys116_acceptance.py -q`
- **Out of scope:** fetching IDX's list automatically; the price-DB cross-check (added when SYS-120 lands).

### SYS-117: merge tool
- **Approach:** `core/entity_resolution.py` holds `normalise_org` and `resolve`. `scripts/merge_entities.py` builds a plan from a read-only snapshot: per listed ticker, the survivor is the tier-1 row with the most mentions; tier-1/2 rows merge into it; tier-3 rows lose the ticker; untickered tier-1/2 rows gain it and merge. Unlisted organisations: rows with the same `normalise_org` name merge (survivor = most mentions). `--apply` executes one group per transaction under a `batch_id`, with the run lock held and no `extract_knowledge` row running. `--undo-batch` replays `entity_merges` and `entity_ticker_removals` newest first.
- AC1 [unit]: Given the resolution table in the architecture file (BCA Syariah, Pertamina MOR V/PGAS, BSI, Garuda Indonesia, BRI Cabang Sumbawa, BRI Medan, INDF/ICBP), when resolved, then each gets the listed tier and ticker.
- AC2 [integration]: Given a fixture with three BBRI variants, one wrong-ticker row and an article that mentions two of the variants, when `--apply` runs, then one BBRI entity holds all mentions once per article, the wrong-ticker row keeps its mentions with a null ticker, and each merged-away name is an alias.
- AC3 [integration]: Given AC2's applied state, when `--undo-batch` runs, then `entities`, `entity_mentions` and `entity_aliases` equal the pre-apply snapshot row for row.
- AC4 [integration]: Given the run lock held or an `extract_knowledge` row in `running`, when `--apply` is invoked, then it exits 2 and changes nothing.
- AC5 [owner]: The production dry-run report (per ticker: tier-1/2 rows and mentions, tier-3 rows and mentions, gains) is attached; after a backup and the owner's approval, the apply's before/after entity counts and the BBRI, PGAS, BBCA, GIAA rows are posted.
- **Verify:** `venv\Scripts\python.exe -m pytest tests/unit/test_sys117_acceptance.py tests/integration/test_sys117_acceptance.py -q`
- **Out of scope:** people and locations; the unique index; changing extraction.
- **Watch:** `mention_count`, `first_seen_at`, `last_seen_at` are recomputed from `entity_mentions`, not added up (a deleted duplicate mention would be counted twice). Deleting from `entity_mentions` at this size relies on DBT-64's indexes; check the plan on the dry run.

### SYS-119: extraction resolves through the same rule
- **Approach:** `_resolve_or_upsert` calls `entity_resolution.resolve` for organisations. Order: existing alias row → tier 1/2 against the anchors (attach to the ticker's entity, create it if absent) → existing entity by `normalise_org` name → new entity with a null ticker. The anchors are loaded once per run. `_infer_subtype` reads the resolved ticker, not the model's. The insert handles a unique-ticker conflict by re-reading (two workers, ADR-004).
- AC1 [unit]: Given the model returns `{"name": "Pertamina MOR V", "ticker": "PGAS"}`, when processed, then the entity is stored with a null ticker and no `emiten` subtype.
- AC2 [unit]: Given `PT Bank Rakyat Indonesia (Persero) Tbk (BRI)` and `BRI` in two articles, when processed, then both mentions point at the one BBRI entity.
- AC3 [unit]: Given the three modules that resolve names, then none defines its own normaliser (source check).
- AC4 [run: 1]: After one scheduled extraction, the query "tickers held by more than one entity" and "entities created today whose `normalise_org` name equals an older entity's" both return 0; results posted.
- **Verify:** `venv\Scripts\python.exe -m pytest tests/unit/test_sys119_acceptance.py -q`
- **Out of scope:** people; re-resolving stored entities (that is SYS-117).

### SYS-118: one entity per ticker
- AC1 [integration]: Given two entities with the same ticker, when the migration runs, then it fails and `schema_migrations` does not list it.
- AC2 [integration]: Given the merge applied, when it runs, then the index exists and a second insert of that ticker is refused.
- AC3 [owner]: Backup, approval, production run posted.
- **Verify:** `venv\Scripts\python.exe -m pytest tests/integration/test_sys118_acceptance.py -q`
- **Out of scope:** uniqueness of names.

### SYS-121: KSEI ingest
- **Approach:** `scripts/ingest_ksei_ownership.py <file> --as-of`. Parse → column check → resolve the issuer by ticker (must be in `listed_companies`) and the holder by `entity_resolution` (new entity when unknown, type ORGANIZATION or PERSON from the file's holder type if present) → classify custodian by a committed pattern list → upsert by `(subject, object, as_of)`. Download the real file before writing the parser; its layout goes in EXPERIMENTS.md.
- AC1 [unit]: Given a file missing an expected column, when ingested, then it raises before any write.
- AC2 [unit]: Given holders `UBS AG SINGAPORE S/A …`, `HSBC-FUND SERVICES …`, `MASYARAKAT` and `PT Dwimuria Investama Andalan`, then the first three are `custodian` and the last `holder`.
- AC3 [integration]: Given the same month ingested twice, then the row count is unchanged; given a second month, then both `as_of` sets exist.
- AC4 [owner]: The top-50 holders by issuer count, with their classification, are attached and reviewed; rows loaded, issuers covered and custodian rows are posted.
- **Verify:** `venv\Scripts\python.exe -m pytest tests/unit/test_sys121_acceptance.py tests/integration/test_sys121_acceptance.py -q`
- **Out of scope:** automatic download; holders under 1%; history before the first file.

### SYS-212 #478: groups from ownership
- **Approach:** `link_graph.build_groups(edges)`: union-find over non-custodian stakes ≥ 20% between entities (an unlisted holder joins its listed holdings). A component with more than 60 listed members is split by removing its lowest-stake edges until none exceeds 60; removed edges are returned for the log. Groups are computed on demand from the latest `as_of`, not stored.
- AC1 [unit]: Given A holds 51% of B and 25% of C, and a custodian holds 30% of C and D, then {A, B, C} is one group and D is not in it.
- AC2 [unit]: Given a holder with 19.99% and one with 20.00%, then only the second creates an edge.
- AC3 [unit]: Given a 70-member component joined through one state holder, then the split yields components of at most 60 and reports the removed edges.
- AC4 [owner]: The size distribution and the five largest groups on production are posted for a sanity check.
- **Verify:** `venv\Scripts\python.exe -m pytest tests/unit/test_sys212_acceptance.py -q`
- **Out of scope:** news links as group edges (M2); board interlocks.

### SYS-120: PriceSource
- **Approach:** a `Protocol` with `bars`, `index_bars`, `trading_days`; `Bar(date, open?, close, volume?, value?)`. `OwnerDbPriceSource` opens a connection with `default_transaction_read_only=on` and maps the owner's schema in one place. Missing optional fields are None and `capabilities()` says which exist, so flags can report "unavailable".
- AC1 [unit]: Given the fake with a gap day, then `trading_days` is exactly the days with an IHSG bar and `bars` never invents a bar.
- AC2 [unit]: Given a source without volume, then `capabilities()` omits it and no bar carries a guessed value.
- AC3 [live: `venv\Scripts\python.exe scripts/experiments/probe_price_source.py`]: prints 60 trading days of BBCA and IHSG and exits 0; a write attempted on the connection is refused.
- AC4 [owner]: The six facts are recorded on the ticket and in the spec.
- **Verify:** `venv\Scripts\python.exe -m pytest tests/unit/test_sys120_acceptance.py -q`
- **Out of scope:** adjusting raw prices (its own ticket if fact 2 says raw); caching.

### SYS-213 #479: `group_divergence` price backtest
- **Approach:** `scripts/experiments/backtest_group_divergence.py`. For every trading day in the price history and every group with ≥ 3 listed members: a member with a big move is a trigger event; members that had not reacted are candidates; outcome at 5 days against the matched baseline (same sector, same day, not reacted, outside the group). It uses `signal_engine` and `signal_gate` functions, so those two modules' return and gate pieces are written here first and reused by the engine. No news is involved, so "group-related news" is not checked: the report says the backtest tests the price half of the detector only, with today's ownership applied to the past.
- AC1 [unit]: Given synthetic bars where group members follow the mover with a two-day lag, then the gate statistic passes; given independent bars, it fails in ≥ 95 of 100 seeds.
- AC2 [unit]: Given two candidates of one trigger event, then they count as one event.
- AC3 [live: the script]: writes a report with events, the statistic, p, direction accuracy, per year, and the two caveats; logged in EXPERIMENTS.md.
- AC4 [owner]: G1 decision recorded on the tracker.
- **Verify:** `venv\Scripts\python.exe -m pytest tests/unit/test_sys213_acceptance.py -q`
- **Out of scope:** the live detector; news conditions; other detectors.

## Notes for M2–M4 (not drafted yet; written when each milestone starts)
- **`extract_links` queue SQL** is the spec's (owner's D1): `count(DISTINCT entity_id) FILTER (entity_type IN ('ORGANIZATION','PERSON')) >= 2`, with no listed-company condition. Check the plan: `entity_mentions` is 1.8M rows; the queue query runs per batch.
- **Entity list in the prompt:** organisations only, capped at 15 by mention order in the article (p99 is 18 entities); the listed ones first.
- **Evidence check:** substring after whitespace normalisation of both sides, against the full `extracted_text`, not the 3,000 characters sent (a sentence cut at the boundary would fail otherwise); `evidence_norm` is that normalised string, casefolded.
- **Direction errors** (supplier ↔ customer) are the likeliest wrong link; the hand-check sheet shows subject and object names in a sentence ("A memasok B") so a swap is visible.
- **Unlisted trigger rule** needs a per-entity 30-day daily mention average: compute from `entity_mentions` by `posted_at` for entities that have a well-backed link to a listed company only, not for all 110k organisations.
- **Limit-locked flag** needs IDX's auto-rejection bands by price tier; they change by regulation. Keep them as a dated table in `signal_engine`, and report the flag unavailable for days before the table's first date.
- **Terkait line:** pure function `(story's entity ids, entity_links, listed_companies) -> [(ticker, phrase)]`; the story's entities come from its `terkait` articles' mentions. With no qualifying link the edition is byte-identical to today's (the test that protects the arcs work).

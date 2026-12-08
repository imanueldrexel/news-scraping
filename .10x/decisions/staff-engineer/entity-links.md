# Entity links: engineering rules for the programme (Staff Engineer, 2026-11-16)

ADR-009 (Accepted 2026-11-16) · architecture `../architect/entity-links.md`. These apply to every ticket under tracker #315.

## One definition each
| Thing | Its one home | Enforced by |
|---|---|---|
| Organisation name normalising and the tier rule | `core/entity_resolution.py` | a test that fails if `merge_entities.py`, `knowledge_extractor.py` or the KSEI ingest define their own `normalise` / strip `Tbk` locally (same pattern as the "never a local `classify_batch`" test) |
| Link validation | `core/link_extractor.validate_link` | unit tests + mutants |
| The well-backed predicate | one SQL fragment in the links datasource | the view test and the detector fixtures read the same constant |
| Returns, sigma, big move, not reacted | `core/signal_engine.py` | detectors import them; a test forbids a detector computing a return itself |
| Reader strings | `core/web_copy.py`, `core/newsletter_copy.py` | the existing copy tests, extended to the new templates |
| Thresholds (2.5, 1.0, 60, 1.2, 50, 0.0125, primary windows) | named constants in `signal_engine` / `signal_gate`, echoed into `engine_version` | a change of any one changes `engine_version` (test) |

## Pure core, thin shell
- Rules, graph building, detectors and the gate are pure functions over plain rows and bars. They take no session, no clock and no network; `today` and the trading calendar are arguments.
- Everything that touches Postgres or the price DB is a datasource with a fake. Unit tests never need a DB; integration tests use `newsaggregator_test` only.
- Randomness (the bootstrap) takes a seed argument. The report prints the seed.

## Production writes
Order and protocol for each (A1, merge, B, A2, link pass, A3, co-mention backfill):
1. Run on `newsaggregator_test`; `tests/integration` output quoted (DBT-22).
2. Dry run on production, read-only, with the report attached to the ticket.
3. `scripts/backup_db.py`; the dump's path and size in the ticket.
4. The owner's approval comment on that ticket.
5. Apply; post before/after counts.
6. Undo is tested in integration before step 2, never first tried on production.

The merge tool and any job that rewrites `entity_mentions` refuse while `extract_knowledge` runs (the run lock, or a `crawl_log` row in `running`), and exit 2 like the FAISS writers do.

## Jobs
- New tasks (`extract_links`, `link_signals`, `link_outcomes`) are dispatched by `CrawlerAPI` and write a `crawl_log` row whose note carries counts, cost and the stop reason. `process_event` logs failures at INFO, so the `crawl_log` row is the only reliable record: every early return sets a status and a reason.
- They use their own composition root. A test asserts that importing the link or signal task does not import `sentence_transformers` or load FAISS.
- Idempotent by key: relations by `(subject, object, type, sitemap_id)`, signals by `(trading_day, detector, trigger, candidate)`, co-mention by week. Re-running a day or a week rewrites the same rows.
- A transient provider error never counts against an article (the OPS-09 rule); a parse or validation failure does (`links_extract_attempts`).

## Schema discipline
- SQL files own the schema; `links_table.py` mirrors them by hand. Each migration ticket adds an integration test that inserts and reads one row through the SQLAlchemy model for every new table (the cheapest drift detector).
- Flags that mirror existing ones use the existing type (`links_extracted` is an integer because `knowledge_extracted` is).
- Dates of news stay int `yyyymmdd` where they already are; new columns use `date` / `timestamptz`.

## Tests and QA
- Every ticket in bounded form (OPS-50): 2–5 criteria, red tests first, one Verify command.
- Mutation targets, named in advance: the tier table (each tier boundary), `validate_link` (each rejection), the well-backed predicate, each detector's exclusions, alignment at 16:00, the event grouping in the gate. Run mutants outside the 07:00/19:00 crawl, the 12:00 newsletter and the 21:00 extraction windows (memory).
- Statistical code is tested on synthetic data with a planted effect (must pass) and with none (must fail in at least 95 of 100 seeds).
- A hand check is a file in `tests/fixtures/` with a verdict column and a scorer script, as SYS-43 did. The prompt version is recorded with the score.
- Web: no `| safe`; one worker; read-only routes; every string from `web_copy`.

## Experiments
Each of these gets an EXPERIMENTS.md entry the session it is run: the merge dry run's tier shares, the KSEI custodian review, the price-DB probe, the backtest, the pilot's precision by type, the queue recount. A failed pilot round is logged with its prompt version.

## Things not to do
- No similarity matching of names, in the merge or at extraction time.
- No model-written ticker stored without the tier rule.
- No return, limit or flag guessed when the price DB cannot support it; it is reported unavailable.
- No detector output in the newsletter by a code path that does not read `LINK_DETECTORS_PASSED`.
- No prices copied into `newsaggregator` beyond the per-signal snapshot.

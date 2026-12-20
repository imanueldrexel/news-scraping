# OPS-90 (#714) -- Optimize Builders 5 & 6 and wire all 6 deterministic nightly intelligence builders into run_scheduled_extraction.py
Status: in-dev
Round: 0 / 3
Red commit: (none yet)
Contract frozen: 2026-12-20

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given `scripts/build_entity_baselines.py` with a mocked Qdrant endpoint, when building entity baselines, then it retrieves vectors via batched POST `/collections/news_l1/points` with graceful error handling, supports watched/active scoping (`--min-mentions`, `--max-entities`, `--limit-entities`, `--dry-run`), and performs 0 DB writes in `--dry-run`. | | no |
| AC2 | unit | Given `scripts/build_affiliations_quotes.py` with keyset-batched article pagination, `--lookback-days` default (preserving `--since-posted-at YYYYMMDD`), and `--dry-run`, when run on extracted and unextracted articles, then it avoids unbounded `fetchall()` on `articles`, skips unextracted articles with no `entity_mentions`, links named speakers on extracted articles, and performs 0 DB writes in `--dry-run`. | | no |
| AC3 | unit | Given `scripts/run_scheduled_extraction.py`, when `_run()` finishes `build_fts_lexeme_df()`, then it runs all 6 deterministic builders (`build_conglomerate_graph.py`, `build_structural_drift.py`, `build_outlet_intelligence_stats.py`, `build_journalist_graph.py`, `build_entity_baselines.py`, `build_affiliations_quotes.py`) in isolated subprocesses where a failing or timing-out builder logs clearly and never aborts subsequent builders or extraction. | | no |
| AC4 | live: venv\Scripts\python.exe scripts/build_entity_baselines.py --dry-run && venv\Scripts\python.exe scripts/build_affiliations_quotes.py --dry-run | Given read-only `--dry-run` against production `newsaggregator` and Qdrant `news_l1`, when both builders run with default scoping, then each finishes in `< 60 s` with peak RSS `< 300 MB`, writes `0` rows (`transaction_read_only = on`), and `build_affiliations_quotes.py` links `> 0` named speakers. | | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops90_acceptance.py -q`

## Out of scope
- New DB tables, migrations (`scripts/migrate.py`), `.env`, `ticker_collisions.txt`, or Windows Task Scheduler edits.
- Enabling any eligibility off-switch (`pr_blast_eligibility.json`, `byline_norm_eligibility.json`, `ews_eligibility.json`).
- Web UI routes (`newscrawler/web/`) or any LLM-calling extraction logic.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)

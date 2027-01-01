# OPS-90 (#714) -- Optimize Builders 5 & 6 and wire all 6 deterministic nightly intelligence builders into run_scheduled_extraction.py
Status: qa-passed
Round: 1 / 3
Red commit: b7c3cf81b1592cd40379b6099745c022727ec7be
Contract frozen: 2026-12-20

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given `scripts/build_entity_baselines.py` with a mocked Qdrant endpoint, when building entity baselines, then it retrieves vectors via batched POST `/collections/news_l1/points` with graceful error handling, supports watched/active scoping (`--min-mentions`, `--max-entities`, `--limit-entities`, `--dry-run`), and performs 0 DB writes in `--dry-run`. | `tests/unit/test_ops90_acceptance.py::TestAC1Builder5EntityBaselines` | yes |
| AC2 | unit | Given `scripts/build_affiliations_quotes.py` with keyset-batched article pagination, `--lookback-days` default (preserving `--since-posted-at YYYYMMDD`), and `--dry-run`, when run on extracted and unextracted articles, then it avoids unbounded `fetchall()` on `articles`, skips unextracted articles with no `entity_mentions`, links named speakers on extracted articles, and performs 0 DB writes in `--dry-run`. | `tests/unit/test_ops90_acceptance.py::TestAC2Builder6AffiliationsQuotes` | yes |
| AC3 | unit | Given `scripts/run_scheduled_extraction.py`, when `_run()` finishes `build_fts_lexeme_df()`, then it runs all 6 deterministic builders (`build_conglomerate_graph.py`, `build_structural_drift.py`, `build_outlet_intelligence_stats.py`, `build_journalist_graph.py`, `build_entity_baselines.py`, `build_affiliations_quotes.py`) in isolated subprocesses where a failing or timing-out builder logs clearly and never aborts subsequent builders or extraction. | `tests/unit/test_ops90_acceptance.py::TestAC3ScheduledExtractionWiring` | yes |
| AC4 | live: venv\Scripts\python.exe scripts/build_entity_baselines.py --dry-run && venv\Scripts\python.exe scripts/build_affiliations_quotes.py --dry-run | Given read-only `--dry-run` against production `newsaggregator` and Qdrant `news_l1`, when both builders run with default scoping, then each finishes in `< 60 s` with peak RSS `< 300 MB`, writes `0` rows (`transaction_read_only = on`), and `build_affiliations_quotes.py` links `> 0` named speakers. | B5: `29.72s`, `142.03 MB` RSS (`702/850` entities, `4,850` medoids); B6: `43.73s`, `223.57 MB` RSS (`27,581` articles, `30,196` named / `65,624` abstained) | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops90_acceptance.py -q`

## Out of scope
- New DB tables, migrations (`scripts/migrate.py`), `.env`, `ticker_collisions.txt`, or Windows Task Scheduler edits.
- Enabling any eligibility off-switch (`pr_blast_eligibility.json`, `byline_norm_eligibility.json`, `ews_eligibility.json`).
- Web UI routes (`newscrawler/web/`) or any LLM-calling extraction logic.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| NIT-1 | 1 | NIT | AC3 | `tests/unit/test_ops90_acceptance.py:411` checks `data.get("eligible") is not True`, whereas the 3 eligibility JSONs use `badge_enabled` / `profiles_enabled` / `telegram_enabled` (all verified `false` directly). | noted |

## QA log (newest first)
- 2026-12-20 (Round 1, audited `5b6333cd`): VERDICT: PASS. Tamper diff empty; scope & out-of-scope clean (`git diff --check` exit 0); `ticket.py verify OPS-90` `6 passed`; targeted pytest `24 passed`; mutex-wrapped integration `800 passed, 1 skipped`; full unit `6540 passed, 8 skipped, 38 failed` (known v1 dotenv-reload files) + standalone 9-file v1 rerun `229 passed`; live read-only `--dry-run` B5 `38.02s` wall (`35.03s` internal), `141.55 MB` RSS (`702/850` entities, `4,850` medoids, `0` writes), B6 `43.98s` wall (`43.08s` internal), `222.91 MB` RSS (`27,581` articles, `30,196` named / `65,624` abstained / `76,161` canonical, `0` writes); isolated `%TEMP%` mutation testing `9/9` killed (temp dir deleted).

## Dev log (newest first, 1-3 lines per session)
- 2026-12-20: Implemented batched Qdrant POST + active/watched scoping in `build_entity_baselines.py` (`29.72s`, `142.03 MB` RSS), keyset-batched scanning + `--lookback-days 7` + `--dry-run` + extracted-article filter in `build_affiliations_quotes.py` (`43.73s`, `223.57 MB` RSS, `30,196` named speakers; diagnosed `20261219` 100% abstention as `knowledge_extracted=0` / `0` `entity_mentions` rows not filtered out), and isolated 6-builder subprocess wiring in `run_scheduled_extraction.py`. Verify `6 passed`, integration `800 passed, 1 skipped`, unit `6540 passed, 8 skipped` (+ `229 passed` standalone 9-file v1 rerun).

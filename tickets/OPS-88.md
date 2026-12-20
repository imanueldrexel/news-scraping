# OPS-88 (#704) -- One-way private read-only newsaggregator -> Stock Signal 2.0 shadow export contract and price-free CI boundary guard
Status: qa-passed
Round: 1 / 3
Red commit: a92962766695558ebaa15917d3fada6009d37838
Contract frozen: 2026-12-20

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given synthetic feature rows with `as_of` timestamps before, on, and after `trade_date`, when exported by `scripts/export_springboard_features.py`, then strictly rows satisfying `as_of <= trade_date` (and `published_at <= cutoff_ts`) are emitted, any future row raises `LookaheadViolationError` in strict mode, missing contingent tables (`disclosure_media_links`, `company_board_members`) are skipped cleanly, and export schemas carry zero price or return columns. | `tests/unit/test_ops88_acceptance.py::TestOps88AC1AntiLookaheadAndSchemaContract` | yes |
| AC2 | unit | Given the full `newscrawler/` and `scripts/` source tree plus a negative fixture importing `PriceSource` in an unallowlisted file, when the static boundary check runs in `tests/unit/test_ops88_acceptance.py`, then it explicitly allow-lists only `newscrawler/core/price_source.py`, `newscrawler/core/market_strip.py`, `newscrawler/core/newsletter_edition.py`, `newscrawler/core/newsletter_generator.py`, `newscrawler/core/signal_engine.py`, `scripts/export_springboard_features.py`, and archived `scripts/experiments/` (7 entries), passes on the repo, and FAILS if any other file references `PriceSource`, `price_source`, `parquet`, `ohlcv`, `yfinance`, or `yahoo`. | `tests/unit/test_ops88_acceptance.py::TestOps88AC2PriceFreeBoundaryGuard` | yes |
| AC3 | integration | Given `newsaggregator_test` seeded with core KSEI deltas, `W_eff`, drift, EWS, and framing rows (without `disclosure_media_links`), when `scripts/export_springboard_features.py --as-of 2026-12-18 --out <tmp>` runs with `transaction_read_only = on`, then it writes a deterministic parquet/CSV shadow manifest with `0` DB writes and exits `0`. | `tests/integration/test_ops88_integration.py::TestOps88IntegrationAC3` | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops88_acceptance.py -q`

## Out of scope
- Running live trading, backtesting alpha, or writing code inside the external `Stock Signal 2.0` repo.
- Removing the pre-existing private personal-newsletter `LakePriceSource` (`SYS-120`) or exposing prices on any commercial route.
- Requiring contingent `idx_disclosures`/`company_board_members` tables before shipping core exports.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| NIT-1 | 1 | NIT | AC3 | `_ensure_readonly_session` `ReadOnlyViolationError` branch is not directly unit-tested in `test_ops88_acceptance.py` (verified via isolated QA probe `M7` and live `ReadOnlySqlTransaction` in `test_ops88_integration.py`). | noted |

## Dev log (newest first, 1-3 lines per session)
- 2026-12-20: Implemented `scripts/export_springboard_features.py` (strictly read-only `transaction_read_only = on`, anti-lookahead `as_of <= trade_date` & `published_at <= cutoff_ts`, `LookaheadViolationError` in strict mode, `ForbiddenColumnError` price/return column guard, deterministic Parquet/CSV/`manifest.json`, graceful skipping of absent optional tables, and exact 7-entry static boundary scanner).
- 2026-12-20 (Rule 10 note, coordinator-approved `msg_641fb6bab0fc`): Updated only `tests/integration/test_ops88_integration.py:311` from `DELETE FROM event_framing_scores` (session-local `TEMP TABLE`, where PostgreSQL permits writes even under `transaction_read_only = on`) to `DELETE FROM entities WHERE entity_id = -1` (permanent table, which genuinely raises `ReadOnlySqlTransaction`). `tests/unit/test_ops88_acceptance.py` is completely untouched from Red commit `a929627`.
- 2026-12-20: Verification: `ticket.py verify OPS-88` (`25 passed in 1.49s`), `tests/integration/test_ops88_integration.py` (`2 passed in 2.37s`), `tests/integration -q` (`798 passed, 1 skipped, 1 failed` — sole failure is `test_schema_matches_orm.py` flagging only `['ksei_ownership_deltas']` from parallel sibling `SYS-338` `#702`), `tests/unit -q` (`6529 passed, 8 skipped, 38 failed` solely from `.env` `NEWSLETTER_FORMAT=v2` dotenv reload across 9 legacy v1 newsletter files; those 9 files rerun standalone with `NEWSLETTER_FORMAT=v1` -> `229 passed in 7.23s`, 0 other failures).

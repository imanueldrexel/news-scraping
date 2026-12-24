# OPS-86 (#691) -- Lightweight top-5 originator fast-lane sitemap/RSS poller (ADR-037 isolated lane)
Status: qa-passed
Round: 2 / 3
Red commit: f8b93db70199ef2b54a3bb5dc607fb1f047d8b75
Contract frozen: 2026-12-19

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given the unified fast-lane poller configured for `KONTAN`, `DETIK`, `ANTARANEWS`, `CNBC`, and `BLOOMBERGTECHNOZ` against mocked sitemaps/feeds, when executing one poll cycle, then it writes strictly to `fast_lane_items`/`fast_lane_stories` (never `sitemaps`, `articles`, `chunks`, or Qdrant), acquires no `.scheduled_crawl.lock`, imports `0` PyTorch/SentenceTransformer/FAISS modules, and runs no duplicate ADR-037 poller. | `tests/unit/test_ops86_acceptance.py::test_ac1_*` | yes (QA 2026-12-19: passed; 3/3 AC1 mutants red; `test_ops86_integration.py` 2/2 passed) |
| AC2 | unit | Given the WIB schedule (`06:30-20:00 WIB`: 5-min `07:00-17:30`, 15-min outside) and simulated HTTP `429 Retry-After` responses, when running the poller loop, then per-source backoff is honored and peak RSS stays `< 200 MB`. | `tests/unit/test_ops86_acceptance.py::test_ac2_*` | yes (QA 2026-12-19: passed; 2/2 AC2 mutants red) |
| AC3 | live: venv\Scripts\python.exe scripts/check_fast_lane_lag.py --hours 24 | Given 24h of live polling across the 5 originators, when measuring `first_seen_at - published_at`, then aggregate listing lag p90 is `<= 30 min`, HTTP `403`/`429` block count is `0`, and scheduled full crawls run with `0` lock collisions. **AC3 changed (owner, 2026-12-24): lag is measured from when the poller could first see the item, `first_seen_at - max(published_at, start of the active window first_seen_at falls in)`; the 20:00-06:30 WIB pause is not counted; the raw `first_seen_at - published_at` percentile is still printed as an informational line; gate unchanged (p90 <= 30 min, 0 HTTP 403/429, 0 lock collisions).** | `scripts/check_fast_lane_lag.py --hours 24` (mocked unit + integration verified; 24h live soak is post-deploy/post-enable) | yes (QA round 2 2026-12-24: live `--hours 24` PASS n=2106 p50/p90/p95 2.97/10.96/14.68 min, 0 HTTP 403/429, 0 lock collisions; independent SQL matches; owner measure change; 5/8 mutants red, 3 survivors NIT) |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops86_acceptance.py -q`

## Out of scope
- Running a second duplicate ADR-037 8-portal poller alongside this unified fast lane.
- Inserting fast-lane articles into corpus `sitemaps`/`articles` tables or provisioning a remote VPS.
- Writing new HTML category-listing scrapers for non-sitemap portals.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| F1 | 1 | NEEDS-DECISION | AC3 | `check_fast_lane_lag.py --hours 24`: p90 485.3 min (gate 30) from 419 overnight-backlog items at the 06:30 resume; active hours p90 12.8 min; 0 blocks; 0 collisions | open (owner) |
| F2 | 1 | FOLLOW-UP | -- | KONTAN LocationParseError + 404 every cycle, failed_sources empty; filed OPS-94 (#732) | filed |
| F3 | 1 | NIT | -- | published_at outliers (DETIK 2018) distort p95/max | noted |
| F1r | 2 | verified | AC3 | owner changed the measure (2026-12-24); live active-window p90 10.96 min <= 30, raw 484.0 shown as info line | verified |
| F4 | 2 | NIT | AC3 | mutant survivors: no test for day roll-back when first_seen is before 06:30 (manual overnight run), for `main()` gating on the active report rather than raw, or for the negative-lag floor; live command covers the second | noted |
| F5 | 2 | NIT | AC3 | by owner definition, an outage in the last active hours that is only caught up at the next 06:30 resume is not counted as lag (cycle_summary still shows it) | noted |
| F6 | 2 | NIT | -- | OPS-94 (#732) will also edit `format_report`; expect a small merge | noted |

## Dev log (newest first, 1-3 lines per session)
- 2026-12-24 QA round 2: PASS. Tamper diff vs f8b93db empty; AC2 constants unchanged vs dev; verify 7 passed; tests/unit 38 failed/6989 passed/8 skipped (38 = known order-dependent, 229 pass standalone), same set is a subset of base dev. Live: new p50/p90/p95 2.97/10.96/14.68 over 2106, raw p90 484.0; own SQL identical. Poller task Running, PID 52736 unchanged, RSS 32.5 MB.
- 2026-12-24: AC3 changed (owner, 2026-12-24, Orca item 127; AC2 and `test_ac2_wib_schedule_cadence` stay frozen): `check_fast_lane_lag.py` now gates on active-window lag (`active_window_lag_minutes`, `compute_active_lag_report` in `fast_lane.py`; schedule constants untouched) and prints the raw percentile as an informational line. Red `fe7f306` (`tests/unit/test_ops86_ac3_active_lag.py`, 7 tests); frozen `test_ops86_acceptance.py` unchanged (`compute_lag_report` keeps raw behaviour). Live read-only `--hours 24`: new p50/p90/p95 3.04/11.02/14.69 min over 2105 items, raw 5.53/484.2/570.0, 0 HTTP 403/429, 0 lock collisions. QA F1 re-check pending; F2 (KONTAN) is OPS-94 #732, not fixed here.
- 2026-12-19: Implemented unified top-5 originator fast-lane poller (`newscrawler/core/fast_lane.py`, `scripts/run_fast_lane_poller.py`), staging migration (`scripts/migrate_fast_lane.sql`, registered in `scripts/migrate.py` with ORM parity in `table.py`), and lag checker (`scripts/check_fast_lane_lag.py`); fixed `_test_conn()` helper in `tests/integration/test_ops86_integration.py` to use `SQLAlchemyClient.get_session().get_bind().raw_connection()`.
- 2026-12-19: Verified `ticket.py verify OPS-86` (7 passed), `tests/unit/test_ops86_acceptance.py` (7 passed; peak RSS `33.23 MB < 200 MB`), `tests/integration/test_ops86_integration.py` (2 passed), full `tests/integration` (780 passed, 1 skipped, 1 failed solely on external parallel sibling-ticket tables `['entity_blast_ppr', 'entity_effective_ownership', 'watch_specs']` in `test_schema_matches_orm.py`; `fast_lane_items`/`fast_lane_stories` matched ORM), and full `tests/unit` with `NEWSLETTER_FORMAT=v1` (6442 passed, 8 skipped + 38 known legacy v1 newsletter dotenv-reload failures verified 229 passed standalone). AC3 24h live polling soak is post-deploy/post-enable.

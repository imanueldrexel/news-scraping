# SRC-67 (#555) -- DETIK entity_mentions keep the next day's posted_at after the SRC-66 repair
Status: qa-passed
Round: 1 / 3
Red commit: 6220478
Contract frozen: 2026-11-30

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | live: `docker exec newsaggregator-postgres psql -U postgres -d newsaggregator -Atc "SELECT count(*) FROM entity_mentions m JOIN sitemaps s USING (sitemap_id) WHERE s.sources='DETIK' AND to_char(m.posted_at,'YYYYMMDD')::int <> s.posted_at"` | Given the SRC-66 apply has run, when a repair runs without `--apply`, then it prints that count and writes nothing; with `--apply` (after an owner-approved `backup_db.py`), the command prints 0. | `scripts/repair_detik_mention_dates.py` dry run on prod 2026-11-30: 0 (SRC-66 not applied yet); awaits the SRC-66 apply, then backup + --apply | yes (QA r1: AC1's command prints 0 over 358,481 DETIK mentions; script on the test DB: dry run 2, apply, re-run 0) |
| AC2 | unit | Given a DETIK mention dated 2026-12-01 whose sitemap's `posted_at` is 20261130, when the repair's update runs, then the mention's `posted_at` is 2026-11-30 and a mention of another source is unchanged. | tests/unit/test_src67_acceptance.py::test_ac2_detik_mention_takes_its_sitemaps_day_and_another_source_is_unchanged | yes (QA r1: passed; 3/3 mutants killed) |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src67_acceptance.py -q`

## Out of scope
- The SRC-66 fields themselves (`sitemaps.published_at`/`posted_at`, `articles.meta_data.posted_at`).
- FAISS docstore dates (`scripts/repair_faiss_posted_at.py`), `entity_comentions` and timeline rebuilds for past days.
- Mentions of sources other than DETIK.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-11-30 round 0: red 6220478. New scripts/repair_detik_mention_dates.py (dry run default; --apply sets each DETIK mention's posted_at to its sitemap's in one UPDATE). Exercised on newsaggregator_test in a rolled-back transaction: dry run 1, apply moves only the DETIK row, re-run 0. Verify 1 passed; tests/unit 5004 passed, 6 skipped. Prod dry run 0 until SRC-66 is applied.

## QA round 1 (2026-11-30 22:35 WIB, HEAD 0596cec, impl 2786fa8, red 6220478) -- PASS
- Verify: 1 passed (RC=0); `tests/unit`: 5004 passed, 6 skipped, 0 failed. No migration or application DB code changed (one new script), integration not run. Red-test diff (`git diff 6220478..HEAD -- tests/unit/test_src67_acceptance.py`): empty.
- AC1 (LIVE): the ticket's SQL prints **0** (358,481 DETIK mentions, 0 stale) after SRC-66's apply (crawl_log 8675); the script's dry run on prod prints 0 and writes nothing. The mention repair itself writes no `crawl_log` row, so its run is evidenced by the state: 43,863 of 43,863 mentions created before the repair window (`created_at` < 2026-11-30 12:00 UTC) on DETIK articles published from 17:00 WIB (sitemap_id <= 516772) carry the WIB date of their article, the rows the bug had moved to the next day (dev measured 35,275 stale before). The backup `newsaggregator_20261130T150522Z.dump` (22:05 WIB) precedes both applies.
- The script on `newsaggregator_test` (`scripts/experiments/qa_20261130/qa_src67_apply_on_test_db.py`, 4 seeded mentions): dry run prints 2 and writes nothing; `--apply` moves the stale DETIK mention 2026-12-01 -> 2026-11-30 and the one dated a day early 2026-11-30 -> 2026-12-01; the KOMPAS mention (2026-12-01 against a 20261130 sitemap) and the correct DETIK mention are unchanged; re-run prints 0; seeds removed.
- AC2 (unit): the update sets the DETIK mention to 2026-11-30 and leaves the KOMPAS one at 2026-12-01. Mutants (scratch copy): source filter removed (red), apply never updates (red), comparison inverted (red) killed; dry run writing (equivalent: `main` commits only under `--apply`) and apply not committed (survived the unit test, killed by the test-DB run: NIT, prod's 0 shows the commit happens) survived.
- Out of scope respected (diff: the new script and the ledger). FAISS dates are SRC-68 #556.

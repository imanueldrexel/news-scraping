# SRC-67 (#555) -- DETIK entity_mentions keep the next day's posted_at after the SRC-66 repair
Status: in-qa
Round: 0 / 3
Red commit: 6220478
Contract frozen: 2026-11-30

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | live: `docker exec newsaggregator-postgres psql -U postgres -d newsaggregator -Atc "SELECT count(*) FROM entity_mentions m JOIN sitemaps s USING (sitemap_id) WHERE s.sources='DETIK' AND to_char(m.posted_at,'YYYYMMDD')::int <> s.posted_at"` | Given the SRC-66 apply has run, when a repair runs without `--apply`, then it prints that count and writes nothing; with `--apply` (after an owner-approved `backup_db.py`), the command prints 0. | `scripts/repair_detik_mention_dates.py` dry run on prod 2026-11-30: 0 (SRC-66 not applied yet); awaits the SRC-66 apply, then backup + --apply | no (apply pending) |
| AC2 | unit | Given a DETIK mention dated 2026-12-01 whose sitemap's `posted_at` is 20261130, when the repair's update runs, then the mention's `posted_at` is 2026-11-30 and a mention of another source is unchanged. | tests/unit/test_src67_acceptance.py::test_ac2_detik_mention_takes_its_sitemaps_day_and_another_source_is_unchanged | yes |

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

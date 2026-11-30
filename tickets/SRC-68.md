# SRC-68 (#556) -- DETIK vectors in NEWS_L1/NEWS_L2 keep the next day's posted_at after the SRC-66 repair
Status: in-qa
Round: 0 / 3
Red commit: n/a (live ACs only, no unit/integration AC)
Contract frozen: 2026-11-30

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | live: `venv\Scripts\python.exe scripts/repair_faiss_posted_at.py --all-mismatches` | Given the SRC-66 repair applied, when the script runs without `--apply`, then it prints the NEWS_L1 and NEWS_L2 counts above (DETIK only) and writes nothing. | dry run 2026-11-30 22:36 WIB: NEWS_L1 3576, NEWS_L2 24603, by source {'DETIK': ...} only, `(dry run: nothing was written)` | yes |
| AC2 | live: the same command | Given an owner-approved backup, no crawl holding the run lock and `--apply`, when the script has run, then a re-run prints 0 documents for NEWS_L1 and NEWS_L2. | --apply 22:37-22:39 WIB (backup backups/sys91_ALL_20261130T153743Z; no crawl started); re-run: NEWS_L1 0, NEWS_L2 0 | yes |
| AC3 | live: `docker exec newsaggregator-postgres psql -U postgres -d newsaggregator -Atc "select count(*) from chunks"` before and after | Given the apply, when it has finished, then the chunk row count and each index's vector count are unchanged (nothing re-embedded). | chunks 2410984 -> 2410984; NEWS_L1 ntotal 294603 -> 294603; NEWS_L2 2116381 -> 2116381 | yes |

## Verify
`venv\Scripts\python.exe scripts/repair_faiss_posted_at.py --all-mismatches`
Expected (from the issue): exits 0 and prints 0 documents for both indexes (after AC2).

## Out of scope
- The SRC-66 and SRC-67 database fields; `entity_comentions` and timeline rebuilds for past days.
- Changing `scripts/repair_faiss_posted_at.py` beyond what AC1-AC3 need.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-11-30 round 0: no code. Dry run matched the issue (3,576 / 24,603, DETIK only); `--apply` with the script's own backup (crawl_log 8674 extract_knowledge was `started`, not a crawl task, so not refused); re-run 0/0; chunks and both ntotal unchanged. Ledger Verify line split: `ticket.py` read the issue's trailing prose as arguments. tests/unit 5004 passed, 6 skipped.

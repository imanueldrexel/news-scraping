# SRC-68 (#556) -- DETIK vectors in NEWS_L1/NEWS_L2 keep the next day's posted_at after the SRC-66 repair
Status: in-dev
Round: 0 / 3
Red commit: (none yet)
Contract frozen: 2026-11-30

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | live: `venv\Scripts\python.exe scripts/repair_faiss_posted_at.py --all-mismatches` | Given the SRC-66 repair applied, when the script runs without `--apply`, then it prints the NEWS_L1 and NEWS_L2 counts above (DETIK only) and writes nothing. | | no |
| AC2 | live: the same command | Given an owner-approved backup, no crawl holding the run lock and `--apply`, when the script has run, then a re-run prints 0 documents for NEWS_L1 and NEWS_L2. | | no |
| AC3 | live: `docker exec newsaggregator-postgres psql -U postgres -d newsaggregator -Atc "select count(*) from chunks"` before and after | Given the apply, when it has finished, then the chunk row count and each index's vector count are unchanged (nothing re-embedded). | | no |

## Verify
`venv\Scripts\python.exe scripts/repair_faiss_posted_at.py --all-mismatches` exits 0 and prints 0 documents for both indexes (after AC2).`

## Out of scope
- The SRC-66 and SRC-67 database fields; `entity_comentions` and timeline rebuilds for past days.
- Changing `scripts/repair_faiss_posted_at.py` beyond what AC1-AC3 need.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)

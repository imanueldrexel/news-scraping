# SRC-68 (#556) -- DETIK vectors in NEWS_L1/NEWS_L2 keep the next day's posted_at after the SRC-66 repair
Status: qa-passed
Round: 1 / 3
Red commit: n/a (live ACs only, no unit/integration AC)
Contract frozen: 2026-11-30

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | live: `venv\Scripts\python.exe scripts/repair_faiss_posted_at.py --all-mismatches` | Given the SRC-66 repair applied, when the script runs without `--apply`, then it prints the NEWS_L1 and NEWS_L2 counts above (DETIK only) and writes nothing. | dry run 2026-11-30 22:36 WIB: NEWS_L1 3576, NEWS_L2 24603, by source {'DETIK': ...} only, `(dry run: nothing was written)` | yes (QA r1: backup-vs-live docstore diff shows exactly 3,576 L1 / 24,603 L2 DETIK changes) |
| AC2 | live: the same command | Given an owner-approved backup, no crawl holding the run lock and `--apply`, when the script has run, then a re-run prints 0 documents for NEWS_L1 and NEWS_L2. | --apply 22:37-22:39 WIB (backup backups/sys91_ALL_20261130T153743Z; no crawl started); re-run: NEWS_L1 0, NEWS_L2 0 | yes (QA r1: re-run prints 0 / 0) |
| AC3 | live: `docker exec newsaggregator-postgres psql -U postgres -d newsaggregator -Atc "select count(*) from chunks"` before and after | Given the apply, when it has finished, then the chunk row count and each index's vector count are unchanged (nothing re-embedded). | chunks 2410984 -> 2410984; NEWS_L1 ntotal 294603 -> 294603; NEWS_L2 2116381 -> 2116381 | yes (QA r1: chunks 2,410,984; `index.faiss` byte-identical to the backup in both indexes) |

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

## QA round 1 (2026-11-30 23:05 WIB, HEAD d7db27b, no code in the ticket, no red commit) -- PASS
- Verify (`scripts/ticket.py verify SRC-68`): exit 0, both indexes `0 document(s) whose posted_at differs`. `tests/unit`: 5010 passed, 6 skipped, 0 failed (the working tree also holds another session's uncommitted SYS-260 edits). No code, migration or DB code changed (the ticket is the repair run), integration not run; no acceptance test file, so no tampering check. Mutants: not applicable, the existing `repair_faiss_posted_at.py` was not touched (`git diff 521dcdc..HEAD -- newscrawler scripts` is empty).
- AC1: the dry run can no longer show the "before" numbers, so the dev's backup `backups/sys91_ALL_20261130T153743Z` is the witness. `scripts/experiments/qa_20261130/qa_src68_docstore_diff.py` (read-only) compares its `index.pkl` with the live one: NEWS_L1 294,603 and NEWS_L2 2,116,381 documents in both, same id maps, 0 content or other-metadata differences, `posted_at` changed on **3,576 L1 and 24,603 L2 documents, all DETIK**, and each new value equals `sitemaps.posted_at`. Those are the ticket's counts.
- AC2: the apply ran 22:37-22:39 WIB under the owner's "SRC-68 tonight" (handoff names `--apply`), with the script's own backup (FAISS pair + 3,576 article / 28,179 chunk / 35,502 mention rows); no crawl-task row in `crawl_log` in that window and no `.scheduled_crawl.lock` now. Re-run now: NEWS_L1 0, NEWS_L2 0 (my own run of the Verify command), and no live document of any source differs from `sitemaps.posted_at`.
- AC3: `select count(*) from chunks` = 2,410,984 (the dev's before value); `index.faiss` is byte-identical to the backup's in NEWS_L1 and NEWS_L2 (`cmp`), `encoder.json` identical, document counts equal: nothing re-embedded, no vector moved.
- Out of scope respected: no SRC-66/SRC-67 field, `entity_comentions` or timeline touched.
- NIT: a running `uvicorn` search process keeps the pre-repair index in memory until it restarts (the repair is for the stores on disk).

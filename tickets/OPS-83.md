# OPS-83 (#647) -- No tool re-enqueues the mismatches check_store_consistency.py --qdrant reports, so a stale extra Qdrant point stays
Status: in-dev
Round: 0 / 3
Red commit: (none yet)
Contract frozen: 2026-12-21

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a level with one missing point, one extra point, one payload mismatch and one difference already queued, when the script runs without `--apply`, then it reports 3 ids for that level, exits 0, adds no `chunk_index_queue` row and calls no Qdrant `upsert`/`set_payload`/`delete`. | | no |
| AC2 | unit | Given 25 extra points on one level, when the script runs with `--apply`, then exactly those 25 `(chunk_id, chunk_level)` pairs are queued and it calls no Qdrant `upsert`/`set_payload`/`delete`. | | no |
| AC3 | integration | Given a point on an in-memory Qdrant with no chunk row in `newsaggregator_test`, when the script runs with `--apply` and the reconciler then drains the queue, then the Qdrant check reports `extra=0` for that level and the queue has 0 rows. | | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops83_acceptance.py -q`

## Out of scope
- Running the reconciler from this script; the operator runs `scripts/reconcile_index.py`.
- Calling this script from the 01:30 index upkeep or any scheduled job.
- Rebuilding or recreating a Qdrant collection.
- `NEWS_L1/` and `NEWS_L2/` (SYS-305 owns their removal).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)

# OPS-83 (#647) -- No tool re-enqueues the mismatches check_store_consistency.py --qdrant reports, so a stale extra Qdrant point stays
Status: qa-passed (round 1 PASS; #647 left open for owner)
Round: 1 / 3
Red commit: b764bbe
Contract frozen: 2026-12-21

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a level with one missing point, one extra point, one payload mismatch and one difference already queued, when the script runs without `--apply`, then it reports 3 ids for that level, exits 0, adds no `chunk_index_queue` row and calls no Qdrant `upsert`/`set_payload`/`delete`. | tests/unit/test_ops83_acceptance.py::test_ac1_* | yes |
| AC2 | unit | Given 25 extra points on one level, when the script runs with `--apply`, then exactly those 25 `(chunk_id, chunk_level)` pairs are queued and it calls no Qdrant `upsert`/`set_payload`/`delete`. | tests/unit/test_ops83_acceptance.py::test_ac2_* | yes |
| AC3 | integration | Given a point on an in-memory Qdrant with no chunk row in `newsaggregator_test`, when the script runs with `--apply` and the reconciler then drains the queue, then the Qdrant check reports `extra=0` for that level and the queue has 0 rows. | tests/integration/test_ops83_integration.py::test_ac3_* | yes |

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
| NIT-1 | 1 | NIT | AC2 | Mutant hard-coding level 1 for every queued pair survives test_ops83_acceptance.py (AC2 puts its 25 extras on level 1 only); level-swap mutant is killed. | noted, not filed |

## Dev log (newest first, 1-3 lines per session)

2026-12-21 dev r1: scripts/requeue_qdrant_mismatches.py (dry run by default; --apply queues via enqueue_chunks, no Qdrant write) + index_consistency.collect_unqueued_mismatches (compare_level on_unqueued hook, uncapped). verify 3 passed; tests/unit 6678 passed 8 skipped; tests/integration 806 passed 1 skipped; verify-index-queue --mutants RESULT: OK.

2026-12-21 QA round 1 (audited Dev 631b34c, Red b764bbe): **VERDICT: PASS**. 0 blockers / 0 follow-ups / 1 nit.
- Tamper: `git diff b764bbe..HEAD` on both OPS-83 test files is empty. Scope: `dev..HEAD` 5 files (+369/-1); `git diff --check` exit 0; 0 migrations, 0 scheduled-job edits; no `upsert`/`set_payload`/`delete` in scripts/requeue_qdrant_mismatches.py or newscrawler/tools/index_consistency.py.
- `ticket.py verify OPS-83`: 3 passed. Targeted unit (-k ops83/index_consistency/reconcile/ops77/sys293/writer_guard): 107 passed, 6579 deselected. `verify-index-queue/check.py --mutants`: RESULT: OK.
- Integration (mutex `Local\ns2_newsaggregator_test_db`, QDRANT_URL=http://127.0.0.1:1): test_ops83_integration.py 1 passed; full tests/integration 806 passed, 1 skipped. tests/unit: 6678 passed, 8 skipped, 0 failures.
- Mutants (isolated TEMP copy, deleted; control 3 passed): 10 run, 9 killed (queue without --apply, include already-queued, truncate to 20, omit missing, omit extra, omit payload, Qdrant delete call, level swap, hook capped at sample limit); survivor = hard-code level 1 (NIT-1).
- AC1 PASS, AC2 PASS, AC3 PASS. $0.0000 LLM spend; no prod DB or live Qdrant writes; :8000 untouched. Due held items (not touched): OPS-86 (#691), SRC-98 (#712).

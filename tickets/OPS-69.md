# OPS-69 (#615) -- Formal check (TLA+) of the chunk_index_queue outbox and Qdrant reconciler
Status: in-qa
Round: 0 / 3
Red commit: 4d1fe07
Contract frozen: 2026-12-08

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | live: `venv\Scripts\python.exe .claude\skills\verify-index-queue\check.py` | Given the model of the code at HEAD, when TLC runs, then each invariant either passes or fails with a counterexample listed in `expected.json` against a filed ticket ID, and the command exits 0 in under 5 minutes. | check.py: HEAD fails only as expected.json lists (SYS-300 #616, SYS-301 #617), exit 0, ~32 s with mutants | yes |
| AC2 | live: `... check.py --mutants` | Given at least 3 mutants that each undo one guard the code has (ack by `chunk_id` only; state read before the queue row; a second reconciler without `.scheduled_crawl.lock`), when TLC runs each, then each is reported violating an invariant that passes on the fixed model (HEAD plus the fixes of the findings listed in `expected.json`), and the command exits 0. | check.py --mutants: fixed model PASS (1,175,344 states), 8/8 mutants violate an invariant, RESULT OK exit 0 | yes |
| AC3 | unit | Given the skill's coverage record, when `tests/unit/test_ops69_acceptance.py` reads it, then every covered file exists and its sync commit is an ancestor of HEAD. | tests/unit/test_ops69_acceptance.py (3 passed) | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops69_acceptance.py -q; if ($?) { venv\Scripts\python.exe .claude\skills\verify-index-queue\check.py --mutants }`

## Out of scope
- Fixing any finding the model reports: each gets its own ticket.
- Qdrant's own durability, the embedder, FTS, and the read path (`retrieve`).
- The FAISS commit protocol (SYS-56/60), retired at the ADR-040 cutover.
- Unbounded proofs: the check covers the stated small scope only.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-08: committed red 4d1fe07 and the skill; handed to QA (status: ready-for-qa).
- 2026-12-08: built .claude/skills/verify-index-queue (TLA+ model, check.py reading facts from code, expected.json, coverage.json). Verify green: 3 unit passed; check --mutants RESULT OK in 32 s, HEAD fails tracked by SYS-300 (#616) / SYS-301 (#617), fixed PASS 1,175,344 states, 8/8 mutants caught; scratch break of the ack SQL caught (exit 1). Uncommitted: awaiting the owner's go.

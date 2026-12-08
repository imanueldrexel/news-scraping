# OPS-73 (#624) -- Stop hook lets a session end with ticket work uncommitted and no QA hand-off when no marker is armed
Status: qa-passed (2026-12-08)
Round: 1 / 3
Red commit: 8d272d3
Contract frozen: 2026-12-08

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given no armed marker and an uncommitted `tickets/<ID>.md` or `tests/unit/test_<id>_acceptance.py`, when the Stop hook runs, then it blocks with a reason naming the ID, the issue number from the ledger title, `Refs #N`, `Status: in-qa` and `status: ready-for-qa`. | tests/unit/test_ops73_acceptance.py::test_ac1_* (2) | yes |
| AC2 | unit | Given a clean tree, uncommitted changes only outside ticket ledgers and acceptance tests, or a last message with a `VERDICT:` line, when the Stop hook runs, then it lets the turn end. | tests/unit/test_ops73_acceptance.py::test_ac2_* (3) | yes |
| AC3 | unit | Given the hook already blocked for the same tree state, when it runs again with nothing changed, then it lets the turn end. | tests/unit/test_ops73_acceptance.py::test_ac3_blocks_once_per_tree_state | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops73_acceptance.py -q`

## Out of scope
- The armed-marker path (red Verify) and its tests.
- Checking GitHub labels or comments: the hook reads only the working tree.
- The skills' text (OPS-72 decides it).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | - | The reminder's text is dev hand-off text; a QA turn that ends without a `VERDICT:` line (mid-batch) gets it too. AC2 exempts only VERDICT turns | logged |

QA round 1 (2026-12-08, audited 448fb93): Verify 6 passed; `tests/unit` 5252 passed, 6 skipped; no integration (no DB code). Tampering: `git diff 8d272d3..HEAD -- tests/unit/test_ops73_acceptance.py` empty. Mutants 10/10 killed (no-marker return None = the bug, once-per-state memory, state hashes bytes, acceptance-test regex, -uall, any-path, VERDICT bypass, Refs/label/issue number in the reason). Live: `ticket.py stop-hook` on the real tree with this ledger uncommitted -> block naming OPS-73 (#624); second run, same state -> no block. Out of scope: marker path and skills untouched; the hook reads only `git status` and files.

## Dev log (newest first, 1-3 lines per session)
- 2026-12-08: no marker -> `_handoff_reminder` blocks once per ticket-work tree state (paths + bytes of uncommitted `tickets/<ID>.md` / acceptance tests). Replayed on OPS-72 replicate 905dae8f (B, uncommitted SYS-288 work): blocks with the hand-off text.

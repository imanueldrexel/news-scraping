# OPS-89 (#709) -- judge_panel.py skips common-repo seed cache on re-runs inside a git worktree
Status: qa-passed
Round: 1 / 3
Red commit: 915c8d0
Contract frozen: 2026-12-21

## Acceptance criteria (the issue body has no AC lines; derived from its Expected section, owner may reword)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a fresh git worktree where only the common-repo seed cache exists, when the cache loads, then every seed row is loaded. | | yes |
| AC2 | unit | Given a worktree where both caches exist, when the cache loads, then the seed loads first, worktree rows win on key collision, and 0 judge calls are made for cached keys. | | yes |
| AC3 | unit | Given a non-worktree run, when the cache loads, then only `cache_path` is read, as before. | | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops89_acceptance.py -q`

## Out of scope
- DB migrations, live LLM calls, prod DB writes, other scripts.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | - | M4 (drop seed/cache_path dedupe) survives: re-reading the same file is idempotent, so no test can see it. Equivalent mutant. | noted |

## QA log
2026-12-21 round 1 PASS (tamper diff empty; git diff --check 0; scope = judge_panel.py + acceptance test + ledger; 0 migrations; ops89 3 passed; ticket.py verify 3 passed; 247 judge_panel-related unit passed; tests/unit 6678 passed 8 skipped; mutants M1,M2,M3,M5,M6,M7 killed, M4 equivalent survivor; temp copy deleted; 0 LLM spend).

## Dev log (newest first, 1-3 lines per session)
2026-12-21: red 915c8d0, fix 26275ee: _cache_load_paths/_load_cache load seed then worktree cache; unit 6678 passed 8 skipped.

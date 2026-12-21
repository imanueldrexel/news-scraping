# OPS-89 (#709) -- judge_panel.py skips common-repo seed cache on re-runs inside a git worktree
Status: ready-for-qa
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

## QA log

## Dev log (newest first, 1-3 lines per session)
2026-12-21: red 915c8d0, fix 26275ee: _cache_load_paths/_load_cache load seed then worktree cache; unit 6678 passed 8 skipped.

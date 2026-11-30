# OPS-62 (#538) -- sys135_terkait_lines --check recomputes a stored edition's Terkait line from mentions written after the edition was built
Status: in-dev
Round: 0 / 3
Red commit: (none yet)
Contract frozen: 2026-11-30

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a stored edition built at time T and a member mention with `created_at` after T, when `--check` recomputes that edition's line, then the mention is not counted and the recomputed line equals the line the code printed at T. | | no |
| AC2 | unit | Given a mention with `created_at` before T, when the line is recomputed, then the mention is counted (no change to today's result for such rows). | | no |
| AC3 | live: `venv\Scripts\python.exe scripts/experiments/sys135_terkait_lines.py --dir digests --label stored --out %TEMP%\ops62.jsonl --check all --min-printed 5` | Given the stored editions up to 2026-11-27, when the check runs, then the 2026-11-27 "BEI suspensi lima saham" line reports `(c) ok`. | | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops62_acceptance.py -q`

## Out of scope
- The edition's own Terkait rule (`newsletter_edition.group_members`), which is correct here.
- Criteria (a) and (b) of SYS-135 AC4, and the `--min-printed` floor.
- Replays (`--label replay`).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)

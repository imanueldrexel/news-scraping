# OPS-66 (#601) -- A status: qa-held label so HELD tickets stop counting against dev's ready-for-qa cap
Status: in-dev
Round: 0 / 3
Red commit: (none yet)
Contract frozen: 2026-12-06

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given `gh` returns 7 `status: ready-for-qa` issues, 4 of them also `status: qa-held`, when `ticket.py show <ID>` prints the queue, then the line is `ready-for-qa queue: 7 (awaiting review 3, held 4)`, and `/implement-issue`'s queue check compares the awaiting-review count with 6. | | no |
| AC2 | unit | Given ledgers with `Held until: 2026-12-08 (...)`, `Held until: 2026-12-13 (...)` and a `qa-held` issue whose ledger has no such line, when `ticket.py held --today 2026-12-09` runs, then it lists the first as due and the third as `no date`, omits the second, and exits 0. | | no |
| AC3 | unit | Given `.claude/qa-rules.md` and `.claude/skills/qa-issue/SKILL.md`, when they are read, then the HELD row adds `status: qa-held` plus a `Held until:` ledger line, PASS removes both status labels, BLOCKED replaces both with `status: qa-failed`, and step 1 of `/qa-issue` runs `ticket.py held`. | | no |
| AC4 | live: `venv\Scripts\python.exe scripts/ticket.py held --check` | Given the tickets HELD today, when the check runs, then every open `qa-held` issue has a `Held until:` line, every ledger whose Status says HELD carries `qa-held`, and it exits 0. | | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops66_acceptance.py -q`

## Out of scope
- a scheduled job that moves labels on the held-until date;
- the cap's value (6), QA rules 1–11, and round counting;
- SYS-135's starved AC4 (an owner decision on that ticket);
- label colours, GitHub project boards.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)

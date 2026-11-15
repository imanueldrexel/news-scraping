# OPS-51 (#470) -- ticket.py init does not read a bare '**Done when:**' line, so legacy QA-filed tickets cannot be initialised
Status: in-qa
Round: 1 / 3
Red commit: 3acbdc7
Contract frozen: 2026-11-15

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a body with a bare `**Done when:**` line followed by `- [ ] item` lines, when `parse_done_when` runs, then it returns one criterion per top-level item. | | yes |
| AC2 | unit | Given the same body, when `ticket.py init` runs, then `tickets/<ID>.md` holds those criteria and exits 0. | | yes |
| AC3 | unit | Given a body with `## Done when` or `- **Done when:**`, when `parse_done_when` runs, then the result is unchanged. | | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops51_acceptance.py -q`

## Out of scope
- Rewriting legacy issue bodies.
- Other heading spellings ("Done-when", "Definition of done").

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
2026-11-15: FIELD_RE also reads a bare **Done when:** line (ticket.py:43); AC3 already passed at red (guard). unit 4423 pass.

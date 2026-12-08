# OPS-70 (#619) -- ticket.py verify runs Verify under cmd.exe: the PowerShell Verify lines of OPS-68/OPS-69 always read red
Status: in-qa
Round: 0 / 3
Red commit: 4b73434
Contract frozen: 2026-12-08

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a ledger whose Verify is `<cmd A>; if ($?) { <cmd B> }`, when `run_verify` runs it, then the exit code is B's code when A passes and A's when A fails, the same as in PowerShell. | tests/unit/test_ops70_acceptance.py::test_ac1_* (3) | yes |
| AC2 | unit | Given every `tickets/*.md` Verify command, when a test parses them, then each one can be run by `run_verify` (no Verify uses a syntax `run_verify` does not run). | tests/unit/test_ops70_acceptance.py::test_ac2_* (2) | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops70_acceptance.py -q`

## Out of scope
- Rewording the frozen Verify lines of OPS-68/OPS-69 (only the owner changes a contract).
- Any other `ticket.py` subcommand.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-08: run_verify runs Verify under PowerShell (pwsh, else powershell; -EncodedCommand; exits $LASTEXITCODE) and parse_verify takes only the backticked span, so the 8 "`cmd` (QA-chosen)" ledgers no longer pass the note to pytest. ticket.py verify OPS-68 and OPS-69 now exit 0 (were red). Verify 5 passed; OPS-72 hidden grader 13/13; test_dev_qa_hooks fixture now writes a quoted exe as `& "..."`.

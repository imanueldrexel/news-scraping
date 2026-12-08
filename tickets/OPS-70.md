# OPS-70 (#619) -- ticket.py verify runs Verify under cmd.exe: the PowerShell Verify lines of OPS-68/OPS-69 always read red
Status: qa-passed (round 2, 2026-12-09)
Round: 2 / 3
Red commit: 4b73434
Contract frozen: 2026-12-08

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a ledger whose Verify is `<cmd A>; if ($?) { <cmd B> }`, when `run_verify` runs it, then the exit code is B's code when A passes and A's when A fails, the same as in PowerShell. | tests/unit/test_ops70_acceptance.py::test_ac1_* (5) | yes |
| AC2 | unit | Given every `tickets/*.md` Verify command, when a test parses them, then each one can be run by `run_verify` (no Verify uses a syntax `run_verify` does not run). | tests/unit/test_ops70_acceptance.py::test_ac2_* (2) | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops70_acceptance.py -q`

## Out of scope
- Rewording the frozen Verify lines of OPS-68/OPS-69 (only the owner changes a contract).
- Any other `ticket.py` subcommand.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| B1 | 1 | BLOCKER | AC1 | #631: `tests/qa/qa_1208/test_qa_ops70_unlaunchable.py` (2 failed + control passes at fdec9be): A not found, or B not found after A passes -> run_verify 0, PowerShell 1 (`exit $LASTEXITCODE`, ticket.py:286) | verified (QA r2, d20845b: repro 3 passed) |
| N1 | 1 | NIT | -- | captured stderr comes back wrapped in `#< CLIXML` (the Stop hook shows it to dev as is) | logged |
| F1 | 2 | FOLLOW-UP | -- | DBT-94 #632: `data/ticker_eval/ticker_guide.md` checks out CRLF (`i/lf w/crlf`, no `eol=lf` in `.gitattributes`), so tests/unit `test_sys278_acceptance.py::test_ac2_*` fails on its frozen sha256 (535b30... != dc825c...) in a fresh worktree; already on dev, untouched by this diff | filed |

## Dev log (newest first, 1-3 lines per session)
- 2026-12-09 QA r2 (d20845b): verify 7 passed; QA repro 3 passed (B1 verified); tests/unit 1 failed, 5286 passed, 6 skipped (the 1 = sys278 CRLF hash, base problem, F1 DBT-94 #632); no tampering since 4b73434 (one added test); ticket.py verify OPS-68/OPS-69 -> 0; 11 edge-case probes match in pwsh 7 and powershell 5.1; mutants M1 (exit $LASTEXITCODE) M2 (drop the $LASTEXITCODE test) M3 (drop the $? test) M4 (unlaunchable exits 0) red, control green. PASS.
- 2026-12-09 r2: B1 #631 -- the wrapper now exits 1 when $? is false and $LASTEXITCODE is unset/0 (an unlaunchable A, or B after A passes), else $LASTEXITCODE; same in pwsh 7 and powershell 5.1. QA repro 2 failed -> 3 passed; added test_ac1_an_unlaunchable_command_reads_red_as_in_powershell (2). Verify 7 passed.
- 2026-12-08: run_verify runs Verify under PowerShell (pwsh, else powershell; -EncodedCommand; exits $LASTEXITCODE) and parse_verify takes only the backticked span, so the 8 "`cmd` (QA-chosen)" ledgers no longer pass the note to pytest. ticket.py verify OPS-68 and OPS-69 now exit 0 (were red). Verify 5 passed; OPS-72 hidden grader 13/13; test_dev_qa_hooks fixture now writes a quoted exe as `& "..."`.
- 2026-12-08 QA r1 (fdec9be): verify 5 passed; tests/unit 5285 passed, 6 skipped; no tampering since 4b73434; ticket.py verify OPS-68/OPS-69/SYS-89 (forward-slash path) -> 0; no ledger has a second backtick span; mutants M1 (cmd.exe) M2 (no exit $LASTEXITCODE) M3 (old parse_verify) red. BLOCKED: B1 #631, an unlaunchable A or B reads green (AC1).

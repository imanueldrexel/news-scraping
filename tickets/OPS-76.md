# OPS-76 (#628) -- poteto prompt hook takes UTF-8 / SHA-256 for a ticket ID and skips the write-ticket reminder
Status: qa-passed (round 1, 2026-12-08)
Round: 1 / 3
Red commit: 70ab74a
Contract frozen: 2026-12-08

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a poteto-mode prompt `/pstack:poteto-mode fix UTF-8 decoding in the detik scraper` or `/pstack:poteto-mode add SHA-256 hashes to the cache`, when `prompt_hook_context` runs, then it returns text naming `write-ticket`. | tests/unit/test_ops76_acceptance.py::test_ac1_* (2) | yes |
| AC2 | unit | Given a poteto-mode prompt naming `SYS-288`, `SRC-03`, `OPS-75`, `DBT-91` or `#611`, when `prompt_hook_context` runs, then it returns None. | tests/unit/test_ops76_acceptance.py::test_ac2_* (5) | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops76_acceptance.py -q`

## Out of scope
- Prompts that are not poteto-mode (OPS-75's Out of scope).
- A `#N` that is not an issue number (for example `#1 priority`).
- Checking that a named ticket exists on GitHub.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | -- | the prefix list SYS/SRC/OPS/DBT is hard-coded; a new area prefix needs this line changed | logged |

## Dev log (newest first, 1-3 lines per session)
- 2026-12-08: NAMED_TICKET_RE matches only the four prefixes in use (SYS|SRC|OPS|DBT, counted over all 548 issue titles) or #N. Verify 7 passed; the hook CLI on the UTF-8 prompt now prints the reminder.
- 2026-12-08 QA r1 (fdec9be): verify 7 passed; tests/unit 5285 passed, 6 skipped; no tampering since 70ab74a; hook CLI on UTF-8/SHA-256/ISO-8601 prompts prints the reminder, SYS-288 prints nothing; mutants M1 (old regex) M2 (no DBT) M3 (no #N) all red. PASS.

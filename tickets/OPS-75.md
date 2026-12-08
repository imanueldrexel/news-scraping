# OPS-75 (#627) -- poteto-mode prompts get a write-ticket-first reminder
Status: qa-passed (round 1, 2026-12-08)
Round: 1 / 3
Red commit: a93365c
Contract frozen: 2026-12-08

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a prompt `/pstack:poteto-mode fix the duplicate chips`, when `prompt_hook_context` runs, then it returns text naming `write-ticket` and `ticket.py next-id`. | tests/unit/test_ops75_acceptance.py::test_ac1_poteto_prompt_without_ticket_gets_the_reminder | yes |
| AC2 | unit | Given a poteto-mode prompt naming `SYS-288` or `#611`, or a prompt without poteto-mode, when `prompt_hook_context` runs, then it returns None. | tests/unit/test_ops75_acceptance.py::test_ac2_* (4) | yes |
| AC3 | unit | Given the hook JSON on stdin, when `ticket.py prompt-hook` runs, then it exits 0 and prints a UserPromptSubmit `additionalContext` object (nothing on bad JSON), and `.claude/settings.json` registers it. | tests/unit/test_ops75_acceptance.py::test_ac3_cli_prints_additional_context_and_is_registered | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops75_acceptance.py -q`

## Out of scope
- Prompts that are not poteto-mode (plain prompts, /qa-issue, /write-ticket itself).
- Blocking the prompt or refusing edits when no ticket exists: the hook only adds context.
- Changing the pstack plugin files.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| F1 | 1 | FOLLOW-UP OPS-76 #628 | - | registered hook command on `{"prompt": "/pstack:poteto-mode fix UTF-8 decoding in the detik scraper"}` (or `... add SHA-256 hashes ...`) prints nothing: `NAMED_TICKET_RE` (`scripts/ticket.py:463`) reads `UTF-8`/`SHA-256` as a ticket ID; control `/pstack:poteto-mode fix the duplicate chips` prints the reminder | filed |
| N1 | 1 | NIT | - | Not yet seen firing in a live session (dev log says so too); the registered command, run by hand with `CLAUDE_PROJECT_DIR` set, prints the UserPromptSubmit object, exit 0 | logged |

## Dev log (newest first, 1-3 lines per session)
- 2026-12-08: `ticket.py prompt-hook` (UserPromptSubmit, `.claude/settings.json`) adds the write-ticket-first context to a `/pstack:poteto-mode` or `/poteto-mode` prompt naming no `XXX-NN`/`#N`. Verify 6 passed; tests/unit 5258 passed, 6 skipped. Not yet seen firing in a live session.

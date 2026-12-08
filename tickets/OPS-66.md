# OPS-66 (#601) -- A status: qa-held label so HELD tickets stop counting against dev's ready-for-qa cap
Status: qa-passed (round 1, 2026-12-07)
Round: 1 / 3
Red commit: 2091855
Contract frozen: 2026-12-06

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given `gh` returns 7 `status: ready-for-qa` issues, 4 of them also `status: qa-held`, when `ticket.py show <ID>` prints the queue, then the line is `ready-for-qa queue: 7 (awaiting review 3, held 4)`, and `/implement-issue`'s queue check compares the awaiting-review count with 6. | `tests/unit/test_ops66_acceptance.py::test_ac1_show_splits_the_queue_into_awaiting_review_and_held` | yes |
| AC2 | unit | Given ledgers with `Held until: 2026-12-08 (...)`, `Held until: 2026-12-13 (...)` and a `qa-held` issue whose ledger has no such line, when `ticket.py held --today 2026-12-09` runs, then it lists the first as due and the third as `no date`, omits the second, and exits 0. | `tests/unit/test_ops66_acceptance.py::test_ac2_held_lists_due_and_undated_tickets_and_omits_future_ones` | yes |
| AC3 | unit | Given `.claude/qa-rules.md` and `.claude/skills/qa-issue/SKILL.md`, when they are read, then the HELD row adds `status: qa-held` plus a `Held until:` ledger line, PASS removes both status labels, BLOCKED replaces both with `status: qa-failed`, and step 1 of `/qa-issue` runs `ticket.py held`. | `tests/unit/test_ops66_acceptance.py::test_ac3_qa_rules_and_skill_move_the_held_label` | yes |
| AC4 | live: `venv\Scripts\python.exe scripts/ticket.py held --check` | Given the tickets HELD today, when the check runs, then every open `qa-held` issue has a `Held until:` line, every ledger whose Status says HELD carries `qa-held`, and it exits 0. | live 2026-12-06: `held --check: 5 qa-held, 0 problem(s)`, exit 0 | yes |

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
| F1 | 1 | NIT | -- | mutant `<=` → `<` in `held`'s due comparison survives the AC tests (no fixture dated today); code is correct | noted |
| F2 | 1 | NIT | -- | `held --check` scans every ledger, so a closed ticket whose Status still says HELD would be reported; none today | noted |

QA round 1 (2026-12-07, audited 764aa74): Verify 3 passed; `tests/unit` 5142 passed, 6 skipped (re-run; the 12-06 run was stopped for low memory); no integration (no DB code). Tampering: `git diff 2091855..HEAD -- tests/unit/test_ops66_acceptance.py` empty. Mutants 8/9 killed (show split, implement-issue step 1, date filter, no-date line, HELD/PASS/BLOCKED rows, qa-issue step 1; F1 survives). AC4 live 12-07: `held --check: 5 qa-held, 0 problem(s)`, exit 0; negative control in scratch (ledger without `Held until:` + HELD ledger on an unlabelled issue) → 2 problems, exit 1. Out of scope: untouched.

## Dev log (newest first, 1-3 lines per session)
- 2026-12-08 (OPS-72 #621): the pre-registered prune rule deleted `.claude/skills/implement-issue/SKILL.md`; AC1's assertion on its queue-cap step is removed, the `show` split-count assertion stays.
- 2026-12-06: red 2091855; `ticket.py show` splits the queue (awaiting review / held), new `ticket.py held [--today] [--check]`; qa-rules HELD/PASS/BLOCKED rows + rule 12, `/qa-issue` step 1, `/implement-issue` step 1, CLAUDE.md queue line. Live: created `status: qa-held`, labelled #595 #593 #587 #553 #312 and added a `Held until:` line to each ledger (dates from each ledger's HELD note). Verify 3 passed; `tests/unit` 5142 passed, 6 skipped.

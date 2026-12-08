# OPS-72 (#621) -- Blinded ablation of agent instruction text (full vs domain-only vs minimal) on OPS-70 and SYS-288, prune rule pre-registered
Status: qa-passed (2026-12-08)
Round: 1 / 3 (HELD on AC4 earlier the same day, round not consumed)
Red commit: 7fa047a
Contract frozen: 2026-12-08

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given the harness's snapshot builder, when it builds A, B and C, then the three trees differ only in the text files the condition lists (no `.py`, test or config file differs). | tests/unit/test_ops72_acceptance.py::test_ac1_* (5) | yes |
| AC2 | unit | Given a stream-json transcript, when the leak audit parses it, then it lists every file the run read and flags any path outside the run's own clone. | tests/unit/test_ops72_acceptance.py::test_ac2_the_audit_lists_reads_and_flags_paths_outside_the_clone | yes |
| AC3 | live: venv\Scripts\python.exe scripts/experiments/ablation/score.py --check | Given the 18 runs, when the scorer runs, then it prints one row per run, one median per condition, and the prune decision as the rule computes it. | score.py --check: 18 rows, medians A 19.5 / B 18.5 / C 19.0, DELETE A\B, DELETE B\C, rc 0 (QA 12-08: re-run, same; medians recomputed by hand from the 18 printed totals) | yes |
| AC4 | owner | The deletions follow the computed decision and nothing else. | CLAUDE.md == conditions.MINIMAL_CLAUDE_MD byte for byte; .claude/skills/implement-issue/ removed; nothing else deleted (carve-out kept). QA 12-08: byte-equal True; `git diff --diff-filter=D 7fa047a..HEAD` = that one SKILL.md | yes (AC4 confirmed (owner, 2026-12-08), incl. keeping `.10x` decisions/reviews/handoff and `.github/ISSUE_TEMPLATE` outside the named carve-out) |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops72_acceptance.py -q`

## Out of scope
- Landing either task's fix (OPS-70 and SYS-288 stay open for their own dev rounds).
- More tasks, more replicates, or re-running after seeing the scores.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | - | 3ac8c4c drops the implement-issue step-1 assertion from `tests/unit/test_ops66_acceptance.py` (a consequence of the AC4 deletion; noted in `tickets/OPS-66.md`; the queue cap returns as a check in OPS-74 AC5) | logged |

QA round 1 review (2026-12-08, audited 448fb93): Verify 6 passed; `tests/unit` 5252 passed, 6 skipped; no integration (no DB code). Tampering: `git diff 7fa047a..HEAD -- tests/unit/test_ops72_acceptance.py` = one added test (C keeps data/ guides), nothing changed or deleted. Mutants 9/9 killed (B keeps workflow, C drops non-md, C drops data/ guides, OPS-72 ledger not excluded, design not stripped, B CLAUDE.md whole, audit: outside/shell .md/Skill). AC3 live re-run rc 0, same table. Out of scope: neither task's fix landed; no re-run after scores.
QA close (2026-12-08): owner confirmed AC4. Verify re-run 6 passed; `tests/unit` 5252 passed, 6 skipped; no code changed since 448fb93 (ledger commits only).

## Dev log (newest first, 1-3 lines per session)
- 2026-12-08: 18/18 runs graded (6 re-run after the account usage limit, C rebuilt before any C run, DBT-90 path fixed in grade.py). Rule: DELETE A\B and B\C -> CLAUDE.md is C's text, implement-issue skill deleted. Process gap (B/C never hand off) became OPS-73 #624. Result entry in EXPERIMENTS.md.

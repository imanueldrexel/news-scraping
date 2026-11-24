# OPS-59 (#526) -- Judge panel: the event_pair task can never calibrate -- OPS-55's recall counts anchors labelled 'undecided', which none is
Status: in-qa
Round: 0 / 3
Red commit: 4a6c2c2
Contract frozen: 2026-11-25

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given 30 `same` and 30 `different` `event_pair` anchors judged as labelled, when calibrated, then `calibrated` is True and the recall line counts `different` anchors (30 of 30). | tests/unit/test_ops59_acceptance.py::test_ac1_a_perfect_panel_on_same_and_different_anchors_calibrates | yes |
| AC2 | unit | Given the same anchors, when the panel answers `undecided` or `same` on 8 of the 30 `different` ones, then the recall is 22 of 30 (0.733) and `calibrated` is False. | tests/unit/test_ops59_acceptance.py::test_ac2_eight_different_anchors_missed_gives_22_of_30_and_uncalibrated | yes |
| AC3 | unit | Given the `rail`, `merge`, `moment` and `moment_label` tasks, then their calibration is unchanged (the OPS-53/55/57/58 acceptance tests pass). | test_ops59_acceptance.py::test_ac3_other_tasks_still_count_their_failing_label (4) + OPS-53/55/57/58 files | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops59_acceptance.py tests/unit/test_ops53_acceptance.py tests/unit/test_ops55_acceptance.py tests/unit/test_ops57_acceptance.py tests/unit/test_ops58_acceptance.py -q`

## Out of scope
- Building `event_pair` anchors or silver pairs (SYS-240).
- Any change to the gate's thresholds.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-11-25 round 0: Task.recall_label (EVENT_PAIR = `different`), `Task.recalled` replaces `task.failing` in the recall term, calibration_text, the per-source lines and scripts/judge_panel.py's summary; other tasks default to `failing`. Verify 45 passed; tests/unit 4754 passed, 2 failed (pre-existing test_repo_hygiene, HANDOFF deletions).

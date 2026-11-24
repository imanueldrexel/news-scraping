# OPS-57 (#515) -- Judge panel: event_pair, moment and moment_label tasks with constructed anchors (splices = mixed, syndicated groups = pure) for the entity timeline
Status: in-qa
Round: 0 / 3
Red commit: 03a53c6
Contract frozen: 2026-11-24

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given the tasks `event_pair`, `moment` and `moment_label`, when the two judges disagree, either says `unsure`, or an answer is unparseable, then the verdict is the safe label and its reason names both answers. Safe labels: `undecided` for `event_pair` (the pair is dropped from a silver set), `mixed` for `moment`, `unsupported` for `moment_label`. | tests/unit/test_ops57_acceptance.py::test_ac1_* | yes |
| AC2 | unit | Given anchor rows with `labeller = constructed` (a splice of two atoms from different events = `mixed`; a syndicated copy group = `pure`), when the task calibrates, then they count as known-label anchors, not `delegate-anchored`, and every result line says `constructed-anchored`. | tests/unit/test_ops57_acceptance.py::test_ac2_* | yes |
| AC3 | unit | Given a `moment` task with fewer than 20 spliced or fewer than 20 pure constructed anchors, when a scored run is asked, then it refuses with `uncalibrated` and names the missing count. | tests/unit/test_ops57_acceptance.py::test_ac3_* | yes |
| AC4 | live: `venv\Scripts\python.exe scripts/judge_panel.py --task moment --calibrate` | On >= 20 spliced and >= 20 pure constructed anchors from the dev entities, it prints: the share of splices flagged `mixed`; the share of pure anchors wrongly flagged; Cohen's kappa; the spend (`eval:<model>`, <= $0.20). | `scripts/judge_panel.py --task moment --calibrate` | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops57_acceptance.py -q`

## Out of scope
- The production pair judge (`core/event_judge.py`, build lane) and the label writer.
- Choosing the dev entities (SYS-240 R0) or any threshold; the pass bars are applied in SYS-241.
- Changes to the `rail` or `merge` tasks.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-11-24 round 1 (cont.): AC4 run live on SYS-243's draw (06e2abd): splices mixed 40/40, pure wrongly flagged 2/40, kappa 0.950, $0.0120, exit 0. No code change.
- 2026-11-24 round 1: tasks event_pair/moment/moment_label, `constructed-anchored`, moment's 20+20 minimum, core/moment_anchors.py (copy group = pure, splice > 7 days = mixed) behind `--task moment --calibrate`. AC4 waits on SYS-243 #525 (R0 split out of SYS-240, owner); smoke on a stand-in draw: 40 splices + 40 pure, $0. Filed OPS-59 #526 (event_pair cannot calibrate).

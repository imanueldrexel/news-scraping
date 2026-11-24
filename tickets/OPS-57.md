# OPS-57 (#515) -- Judge panel: event_pair, moment and moment_label tasks with constructed anchors (splices = mixed, syndicated groups = pure) for the entity timeline
Status: qa-passed
Round: 1 / 3
Red commit: 03a53c6
Contract frozen: 2026-11-24

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given the tasks `event_pair`, `moment` and `moment_label`, when the two judges disagree, either says `unsure`, or an answer is unparseable, then the verdict is the safe label and its reason names both answers. Safe labels: `undecided` for `event_pair` (the pair is dropped from a silver set), `mixed` for `moment`, `unsupported` for `moment_label`. | tests/unit/test_ops57_acceptance.py::test_ac1_* | yes (QA 11-25: passed; 5 mutants red) |
| AC2 | unit | Given anchor rows with `labeller = constructed` (a splice of two atoms from different events = `mixed`; a syndicated copy group = `pure`), when the task calibrates, then they count as known-label anchors, not `delegate-anchored`, and every result line says `constructed-anchored`. | tests/unit/test_ops57_acceptance.py::test_ac2_* | yes (QA 11-25: passed; 8 mutants red) |
| AC3 | unit | Given a `moment` task with fewer than 20 spliced or fewer than 20 pure constructed anchors, when a scored run is asked, then it refuses with `uncalibrated` and names the missing count. | tests/unit/test_ops57_acceptance.py::test_ac3_* | yes (QA 11-25: passed; 5 mutants red) |
| AC4 | live: `venv\Scripts\python.exe scripts/judge_panel.py --task moment --calibrate` | On >= 20 spliced and >= 20 pure constructed anchors from the dev entities, it prints: the share of splices flagged `mixed`; the share of pure anchors wrongly flagged; Cohen's kappa; the spend (`eval:<model>`, <= $0.20). | `scripts/judge_panel.py --task moment --calibrate` | yes (QA 11-25 LIVE: 40 + 40 anchors, exit 0) |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops57_acceptance.py -q`

## Out of scope
- The production pair judge (`core/event_judge.py`, build lane) and the label writer.
- Choosing the dev entities (SYS-240 R0) or any threshold; the pass bars are applied in SYS-241.
- Changes to the `rail` or `merge` tasks.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | - | report_calibration's per-source recall lines now carry the anchor tag for every task, so `--task merge --calibrate --constructed` recall lines gain ` [delegate-anchored]`: output only, OPS-58's tests pass | open |
| N2 | 1 | NIT | - | moment anchors are drawn over `now() - 60 days` (scripts/judge_panel.py MOMENT_DAYS), so the AC4 anchor set drifts day to day and a later rerun re-asks (and pays for) new items; today's rerun still hit the cache for all 80 | open |

## Dev log (newest first, 1-3 lines per session)
- 2026-11-24 round 1 (cont.): AC4 run live on SYS-243's draw (06e2abd): splices mixed 40/40, pure wrongly flagged 2/40, kappa 0.950, $0.0120, exit 0. No code change.
- 2026-11-24 round 1: tasks event_pair/moment/moment_label, `constructed-anchored`, moment's 20+20 minimum, core/moment_anchors.py (copy group = pure, splice > 7 days = mixed) behind `--task moment --calibrate`. AC4 waits on SYS-243 #525 (R0 split out of SYS-240, owner); smoke on a stand-in draw: 40 splices + 40 pure, $0. Filed OPS-59 #526 (event_pair cannot calibrate).

## QA round 1 (2026-11-25 05:45 WIB, HEAD 962a7d8, red 03a53c6, work a482fdf) -- PASS
- verify 15 passed; tests/unit 4748 passed, 6 skipped, 2 failed (test_repo_hygiene x2, uncommitted HANDOFF deletions; not this diff); no DB code: tests/integration run anyway for the queue, 269 passed, 1 skipped.
- Red-test diff since 03a53c6: additions only (test_ac2_copy_groups_are_pure_and_splices_more_than_seven_days_apart_are_mixed, noted in the dev comment); no red test changed.
- Mutants (scratch copy, scripts/experiments/qa_20261125/qa_ops57_r1_mutants.py): 18/18 killed. AC1: each task's safe label swapped (x3), event_pair unregistered, moment prompt without articles. AC2: constructed never recognised, tagged delegate, recall lines untagged, pure anchors labelled delegate, splice gap/title checks gone, one-outlet groups pure, members unsorted. AC3: min_each 0, gate ignores minimum, scored run gates without task, missing text without count, 20 not enough.
- AC4 (LIVE): `judge_panel.py --task moment --calibrate` -> constructed anchors from 30 dev entities: splice 40, syndicated 40; `splices flagged mixed 40 of 40 (1.000); pure anchors wrongly flagged 2 of 40 (0.050); Cohen's kappa 0.950; spend $0.0000 (eval:<model>) [constructed-anchored]`, exit 0. $0 = all 80 replies served from reports/judge_panel/moment_cache.jsonl (the dev's priced run: $0.0120 <= $0.20).
- Out of scope: core/event_judge.py untouched; rail/merge Task definitions unchanged (N1 is output only); no threshold chosen.

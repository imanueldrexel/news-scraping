# OPS-55 (#513) -- Judge panel calibration: also require Cohen's kappa >= 0.60 and >= 3/4 recall on >= 10 failing-label anchors (a rubber stamp must not calibrate)
Status: closed
Round: 1 / 3
Red commit: 7ee87f6
Contract frozen: 2026-11-24

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given anchors and verdicts where every verdict is the passing label (agreement >= 0.90), when a scored run is asked, then it refuses with `uncalibrated` and prints agreement, kappa 0.000 and the failing-label recall. | tests/unit/test_ops55_acceptance.py::test_ac1_a_rubber_stamp_with_high_agreement_is_uncalibrated | yes (QA 11-24 r1: passed; mutants red) |
| AC2 | unit | Given agreement >= 0.90 and kappa >= 0.60 but the panel finds fewer than 3/4 of the failing-label anchors (7 of 13), or fewer than 10 failing-label anchors exist, when a scored run is asked, then it refuses with `uncalibrated` and prints the count and the recall. | tests/unit/test_ops55_acceptance.py::test_ac2_kappa_above_the_floor_but_seven_of_thirteen_found_is_uncalibrated, tests/unit/test_ops55_acceptance.py::test_ac2_fewer_than_ten_failing_label_anchors_is_uncalibrated | yes (QA 11-24 r1: passed; mutants red) |
| AC3 | unit | Given agreement >= 0.90, kappa >= 0.60, >= 10 failing-label anchors and >= 3/4 of them found, when a scored run is asked, then it scores at the Wilson bound as OPS-53 does, and every result line prints agreement, kappa and recall. | tests/unit/test_ops55_acceptance.py::test_ac3_a_calibrated_panel_scores_at_the_wilson_bound_and_prints_agreement_kappa_recall, tests/unit/test_ops55_acceptance.py::test_ac3_a_calibrated_panel_is_what_calibrated_reports | yes (QA 11-24 r1: passed; mutants red) |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops55_acceptance.py -q`

## Out of scope
- The merge task, its anchors file and per-merge undo (SYS-225 AC4).
- The second judge's model (OPS-54 #512).
- New owner anchors for the rail. Its 8 `noise` rows leave it uncalibrated until it has 10.
- Prediction-powered inference or any other estimator.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | - | mutants `kappa floor dropped` and `kappa None passes` survive the AC tests: no case has agreement, recall and count met with kappa < 0.60. HEAD is right (13/13 found, 17/167 flagged: agreement 0.906, kappa 0.560 -> uncalibrated). No AC names that case | open |
| N2 | 1 | NIT | - | scripts/judge_panel.py: the prune and --calibrate lines print the new gate (text only; prune logic, merge task, anchors file untouched) | open |
| N3 | 1 | NIT | - | OPS-53 `_calibrated()` and SYS-225 `_prune()` fixtures given 10 failing rows the panel finds (assertions unchanged, dev-log noted); the behaviour they encoded (an all-passing sheet calibrates) is what D5 removed | open |

## Dev log (newest first, 1-3 lines per session)
- 2026-11-24: `calibrated()` adds kappa >= 0.60 and recall >= 0.75 on >= 10 failing-label rows (Calibration.failing_n/failing_found); scored-run, --calibrate and --prune lines print agreement, kappa, recall (6e545d8). OPS-53 `_calibrated` and SYS-225 `_prune` fixtures given 10 failing rows the panel finds (assertions unchanged). Live cached replay `--task merge --calibrate`: 0.889 / 0.418 / 9 of 13 -> uncalibrated, $0. Verify 5 passed; tests/unit 4710 passed, 2 failed (test_repo_hygiene, pre-existing).

## QA round 1 (2026-11-24, HEAD d7b0aae, red 7ee87f6) -- PASS
- verify 5 passed; tests/unit 4716 passed, 6 skipped, 2 failed (test_repo_hygiene, uncommitted HANDOFF_*.md deletions; not this diff), run at d7b0aae this session; no DB code, no integration run. Red-test diff 7ee87f6..HEAD: empty.
- AC1 rubber stamp (180 rows, 0 found): uncalibrated, prints agreement 0.928, kappa 0.000, recall 0.000. AC2 7/13 (kappa 0.684) and 9/9 (< 10 rows): uncalibrated with count and recall. AC3: 8/300 scored at wilson_upper, PASS line carries agreement/kappa/recall; calibrated() agrees.
- Mutants (scratch copy, scripts/experiments/qa_20261124/qa_ops55_r1_mutants.py): 5/7 killed (recall floor, count floor, recall over failing anchors only, result-line text, uncalibrated-line recall); 2 survivors = N1.
- Live (cached, $0): `judge_panel.py --task merge --calibrate` -> 0.889 / 0.418 / 9 of 13 -> uncalibrated (dev's run; same numbers in OPS-58's run at HEAD).
- Out of scope holds: no change to the merge task, guide, prompt, anchors file, undo, judges or estimator (N2 is print text only).

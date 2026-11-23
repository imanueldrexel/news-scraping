# OPS-53 (#509) -- Frozen two-family judge panel for semantic quality bars: strict combination, calibrated on the owner's labels, conservative Wilson bound (replaces owner hand checks)
Status: in-qa
Round: 0 / 3
Red commit: 21331ec
Contract frozen: 2026-11-23

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given the two judges' answers on one item, when they disagree, or either is `unsure` or unparseable, then the panel verdict is the task's failing label and its reason names both answers; when they agree, the verdict is that label. | | yes (dev: test_ac1_* 10 tests passed) |
| AC2 | unit | Given n panel verdicts with k failures and a bar, when the run is scored, then it prints k, n, the point rate and the one-sided 95% Wilson upper bound of k/n, and says PASS only when the bound is <= the bar's failure rate: 3 of 100 against precision >= 0.95 is FAIL (bound 0.073), 8 of 300 is PASS. | | yes (dev: test_ac2_wilson_bound_* passed) |
| AC3 | unit | Given a task whose panel agrees with its owner-labelled anchor rows on < 0.90, or that has fewer than 30 such rows, when a scored run is asked, then it refuses with the named reason `uncalibrated` and prints the agreement. A task whose anchors are delegate labels only prints `delegate-anchored` on every result line. | | yes (dev: test_ac3_* 2 passed) |
| AC4 | live: `venv\Scripts\python.exe scripts/judge_panel.py --task rail --calibrate` | On the owner's 50 rail spot-check rows (`reports/rail_eval/heldout/owner_spot_check.csv`), it prints the panel's agreement, Cohen's kappa and the spend (logged as `eval:<model>`, <= $0.10), and exits 0 whatever the agreement. | | partial (dev 11-23 live: 23 of 50 rows, agreement 0.522, kappa -0.115, $0.0039; stopped exit 2 at gemini-2.5-flash's free-tier 20/day; resumes from the cache after the 11-24 and 11-25 resets) |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops53_acceptance.py -q`

## Out of scope
- Tasks other than `rail` (the merge task is SYS-225's AC4; each later ticket adds its own guide).
- Re-judging closed tickets, or the rail v2 held-out 0.130 (kept by the owner's revert a34dabf).
- OPS-18's filter drift audit, a third judge, fine-tuning a judge, and any UI for owner flags (a flag is a row appended to the task's anchor file).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-11-23 round 0: core/judge_panel.py (Task/RAIL, parse_answer, strict combine, Panel logging eval:<model> + reply cache, wilson_upper, calibrate, scored_run) + scripts/judge_panel.py --calibrate. AC3 read: owner rows when the task has any, else delegate rows under the same gate, tagged delegate-anchored (merges have no owner anchor, ADR-035). A transient no-answer leaves the item unjudged (OPS-09); Gemini paced to 5/min. AC4 live partial: Gemini free tier 20/day. Verify 13 passed; tests/unit 4684 passed, 2 failed (test_repo_hygiene, pre-existing).

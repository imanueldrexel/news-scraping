# OPS-56 (#514) -- Judge panel: a glm-5.3-flash reply cut at max_tokens counts as the failing label and is cached (3 of 50 rail rows)
Status: in-qa
Round: 0 / 3
Red commit: a13c9a1
Contract frozen: 2026-11-24

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a judge whose reply ended on the token cap (finish reason `length`), when the panel asks it, then the item is left unjudged with a reason naming the judge and the cap (not the failing label), and the reply is not cached, so a rerun asks again. | | yes (3 tests green) |
| AC2 | live: `venv\Scripts\python.exe scripts/judge_panel.py --task rail --calibrate` | Given the three cut cache rows removed, when the calibration reruns, then all 50 rows are judged and no reply of either judge is cut at the cap (stderr has no `cut at max_tokens` line). | | yes (4th rerun: 50/50, stderr empty, exit 0; Ferron cut 2 of 3 reruns first, EXPERIMENTS 2026-11-24) |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops56_acceptance.py -q`

## Out of scope
- The panel's agreement or kappa on the rail (D4 research, OPS-55's floor).
- Extraction's own handling of a cut reply (SYS-78), and the warning's "article" wording, which is extraction's.
- Changing the DeepSeek judge or the judge models.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-11-24 round 0: `Completion.cut_at` (finish reason `length`) -> `Panel._ask` logs the spend, then raises NoAnswer naming judge and cap, no cache. Live: 3 cut rows deleted; Ferron cut again on 2 of 3 reruns (unjudged, retried), 50/50 on the 3rd.

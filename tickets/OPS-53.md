# OPS-53 (#509) -- Frozen two-family judge panel for semantic quality bars: strict combination, calibrated on the owner's labels, conservative Wilson bound (replaces owner hand checks)
Status: qa-passed
Round: 1 / 3
Red commit: 21331ec
Contract frozen: 2026-11-23

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given the two judges' answers on one item, when they disagree, or either is `unsure` or unparseable, then the panel verdict is the task's failing label and its reason names both answers; when they agree, the verdict is that label. | | yes (QA r1: passed; majority/first-answer mutant red, 7 tests) |
| AC2 | unit | Given n panel verdicts with k failures and a bar, when the run is scored, then it prints k, n, the point rate and the one-sided 95% Wilson upper bound of k/n, and says PASS only when the bound is <= the bar's failure rate: 3 of 100 against precision >= 0.95 is FAIL (bound 0.073), 8 of 300 is PASS. | | yes (QA r1: passed; z and point-rate mutants red) |
| AC3 | unit | Given a task whose panel agrees with its owner-labelled anchor rows on < 0.90, or that has fewer than 30 such rows, when a scored run is asked, then it refuses with the named reason `uncalibrated` and prints the agreement. A task whose anchors are delegate labels only prints `delegate-anchored` on every result line. | | yes (QA r1: passed; 0.90, 30-row and tag mutants red; N1) |
| AC4 | live: `venv\Scripts\python.exe scripts/judge_panel.py --task rail --calibrate` | On the owner's 50 rail spot-check rows (`reports/rail_eval/heldout/owner_spot_check.csv`), it prints the panel's agreement, Cohen's kappa and the spend (logged as `eval:<model>`, <= $0.10), and exits 0 whatever the agreement. | | yes (QA r1 LIVE 11-24: 50 of 50 rows, agreement 0.680, kappa 0.010, spend $0.0000 this run from cache; eval: logged 0.0121 deepseek + 0.0047 glm = ~$0.017 <= $0.10; exit 0) |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops53_acceptance.py -q`

## Out of scope
- Tasks other than `rail` (the merge task is SYS-225's AC4; each later ticket adds its own guide).
- Re-judging closed tickets, or the rail v2 held-out 0.130 (kept by the owner's revert a34dabf).
- OPS-18's filter drift audit, a third judge, fine-tuning a judge, and any UI for owner flags (a flag is a row appended to the task's anchor file).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | - | NIT | - | mutant calibrating on all anchors instead of owner rows (judge_panel.py:155 `owner or anchors` -> `anchors`) survives: no test mixes owner and delegate rows. HEAD is right | open |
| N2 | - | NIT | - | wilson_upper(0, 0) divides by zero (n=0); no caller scores an empty run today | open |

## Dev log (newest first, 1-3 lines per session)
- 2026-11-23 round 0: core/judge_panel.py (Task/RAIL, parse_answer, strict combine, Panel logging eval:<model> + reply cache, wilson_upper, calibrate, scored_run) + scripts/judge_panel.py --calibrate. AC3 read: owner rows when the task has any, else delegate rows under the same gate, tagged delegate-anchored (merges have no owner anchor, ADR-035). A transient no-answer leaves the item unjudged (OPS-09); Gemini paced to 5/min. AC4 live partial: Gemini free tier 20/day. Verify 13 passed; tests/unit 4684 passed, 2 failed (test_repo_hygiene, pre-existing).

## QA round 1 (2026-11-24, HEAD 6bb4021, red 21331ec) -- PASS
- verify 13 passed; tests/unit 4687 passed, 6 skipped, 2 failed (test_repo_hygiene, uncommitted HANDOFF deletions; not this diff). No DB schema/code changed (usage rows only): integration not run. Red-test diff since 21331ec: empty.
- Note: OPS-54 (6bb4021) replaced the second judge with glm-5.3-flash after the dev hand-off; AC4 audited against that panel.
- Mutants (scratch copy): 6/7 killed; survivor N1.
- AC4 LIVE (read-only apart from eval usage rows): `scripts/judge_panel.py --task rail --calibrate` -> `panel (deepseek-v4-flash, glm-5.3-flash) agreement 0.680 on 50 of 50 owner rows, Cohen's kappa 0.010; spend $0.0000 + 0 unpriced calls`, exit 0. AC4 requires only printing and exit 0 whatever the agreement: met. (0.680 < 0.90 means any rail scored run refuses `uncalibrated`; that is the gate working, not an AC failure.)
- Out of scope: only the rail task exists. Holds.

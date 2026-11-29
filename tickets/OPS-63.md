# OPS-63 (#543) -- Judge panel: measure the moment panel's false-fail rate on 200 script-verified pure multi-outlet anchors (shared verbatim quote, same day, not copies)
Status: in-qa
Round: 1 / 3
Red commit: 91735be
Contract frozen: 2026-11-29

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given candidate article groups, when `timeline_panel_anchors.build_pure_anchors` runs, then a group is kept only if it has: >= 2 articles from >= 2 distinct outlets; one WIB publication day; a shared verbatim quote of >= 12 normalised tokens in every member's body; every pair at MinHash Jaccard < 0.8 (not copies). | | yes |
| AC2 | unit | Given fake verdicts, when the report is built, then it gives, each with a one-sided Wilson upper bound (`judge_panel.wilson_upper`): each judge's false-fail rate (`mixed` or `unsure` on a pure anchor); the strict-AND false-fail rate; the false-fail rate per size stratum. | | yes |
| AC3 | unit | Given `scripts/experiments/timeline_panel_anchors.py` with fake providers, then: every DB read is read-only; usage is logged only as `eval:`; the frozen panel caches (`reports/judge_panel/moment_cache.jsonl`) and the SYS-241..254 reports are not written; spend stops at `<= $1.00`; fewer than 200 anchors, or any unjudged anchor, exits 1. | | yes |
| AC4 | live: `venv\Scripts\python.exe scripts/experiments/timeline_panel_anchors.py --dev` | Given the R0 dev window (central-only), when it builds >= 200 anchors and runs the frozen `moment` panel, then: it exits 0 and writes `reports/timeline_eval/panel_anchor_falsefail.json`; it prints the AC2 rates; EXPERIMENTS.md logs them. | | yes |
| AC5 | owner | Given the result, an AND false-fail upper bound `<= 0.02` keeps the n=100 gate as is. Otherwise the owner chooses a pre-registered n (e.g. 400, pass at 370) or split adjudication before the next gate run. | | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops63_acceptance.py -q`

## Out of scope
- Changing the panel's models, prompts, guides, strict-AND rule or any bar.
- A third-family shadow judge (its own ticket once a model is priced).
- Grey-zone mixed anchors; event frames (SYS-255).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-11-29 r1: new scripts/experiments/timeline_panel_anchors.py (anchors, report, run_anchors; own cache file, spend cap via started-item ceiling). Live run: 376 anchors, 300 judged, $0.04, AND false-fail 28/300 upper 0.125; 16 of 28 are both-fail on anchors that are not one occurrence (EXPERIMENTS 2026-11-29). AC5 awaits owner.

# OPS-56 (#514) -- Judge panel: a glm-5.3-flash reply cut at max_tokens counts as the failing label and is cached (3 of 50 rail rows)
Status: closed
Round: 2 / 3
Red commit: a13c9a1
Contract frozen: 2026-11-24

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a judge whose reply ended on the token cap (finish reason `length`), when the panel asks it, then the item is left unjudged with a reason naming the judge and the cap (not the failing label), and the reply is not cached, so a rerun asks again. | | yes (QA r1: 3 passed; 5/5 mutants killed; r2: 4 passed) |
| AC2 | live: `venv\Scripts\python.exe scripts/judge_panel.py --task rail --calibrate` | Given the three cut cache rows removed, when the calibration reruns, then all 50 rows are judged and no reply of either judge is cut at the cap (stderr has no `cut at max_tokens` line). | | yes (QA r2: literal command x3 in a scratch tree copy, 3 GLM rows deleted each time: 50/50, stderr empty, exit 0; B1 repro cut 0 of 9) |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops56_acceptance.py -q`

## Out of scope
- The panel's agreement or kappa on the rail (D4 research, OPS-55's floor).
- Extraction's own handling of a cut reply (SYS-78), and the warning's "article" wording, which is extraction's.
- Changing the DeepSeek judge or the judge models.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| B1 | 1 | BLOCKER | AC2 | #522: `scripts/experiments/qa_20261124/ops56_fresh_rerun.py --trials 3` -> `cut 4 of 9 GLM calls`, exit 1; control `--control` 0 of 4, exit 0; dev's own runs 1-2 cut Ferron | verified (r2: cut 0 of 9; 2/2 mutants killed) |
| N1 | 1 | NIT | - | GLM's cut warning still says "the article will fail to parse" on a judge call (extraction's wording; Out of scope) | deferred |

## Dev log (newest first, 1-3 lines per session)
- 2026-11-24 round 2 (B1 #522): GLM's cut is runaway reasoning under effort "none" (1/6 at 3000, 1/12 even at 12000); "low" 0/27. GLM judge now `reasoning_effort="low"` (new provider arg, default "none": DeepSeek/extraction unchanged). AC2 x3 after deleting the 3 rows: 50/50, stderr empty. Test `test_b1_*` added.
- 2026-11-24 round 0: `Completion.cut_at` (finish reason `length`) -> `Panel._ask` logs the spend, then raises NoAnswer naming judge and cap, no cache. Live: 3 cut rows deleted; Ferron cut again on 2 of 3 reruns (unjudged, retried), 50/50 on the 3rd.

## QA round 1 (2026-11-24, HEAD bbdaa56, fix 2bff33e, red a13c9a1) -- BLOCKED (1)
- verify 3 passed; tests/unit 4704 passed, 6 skipped, 2 failed (test_repo_hygiene x2, uncommitted HANDOFF_*.md deletions; not this diff). No DB code: integration not run. Red-test diff since a13c9a1: empty.
- AC1: cut reply -> NoAnswer naming judge + cap, spend logged, nothing cached, rerun asks again. Mutants (scratch copy, scripts/experiments/qa_20261124/ops56_mutants.py): 5/5 killed (panel ignores cut_at, provider never sets it, raise before log, cache before raise, reason drops the cap). PASS.
- AC2: the literal command now makes no calls (all cached): 50/50, stderr empty, $0.0000, exit 0. The Given re-done in memory (3 GLM rows dropped, real cache untouched), 3 trials: cut 4 of 9 GLM calls, every trial had a `cut at max_tokens` line; control 0 of 4. Dev's runs 1-2 cut Ferron too. FAIL -> B1 #522. Output: scripts/experiments/qa_20261124/ops56_output.txt. QA spend $0.0033.
- Out of scope: diff touches only the provider's Completion and Panel._ask; no DeepSeek/model change, extraction's warning unchanged. Holds.
## QA round 2 (2026-11-24, HEAD 0cd17ca, fix 0cd17ca, red a13c9a1) -- PASS
- verify 4 passed; tests/unit 4705 passed, 6 skipped, 2 failed (same test_repo_hygiene x2 as r1, uncommitted HANDOFF_*.md deletions; not this diff). No DB code: integration not run. Red-test diff since a13c9a1: additions only (test_b1_*, with Dev-log note).
- B1 (#522): `ops56_fresh_rerun.py --trials 3` at HEAD -> `cut 0 of 9 GLM calls`, exit 0 (r1: 4 of 9). AC2 literal, in a scratch copy of HEAD (real cache untouched): cache 122 -> 119 (3 GLM rows dropped), `judge_panel.py --task rail --calibrate` x3, each from the 119-row cache: 50 of 50, stderr 0 lines, 0 `cut at max_tokens`, exit 0, $0.0001-0.0002. Mutants (scratch copy): GLM judge back to "none" -> test_b1 red; provider ignores the arg (hard-coded "none") -> test_b1 red. 2/2 killed. Verified.
- Out of scope: DeepSeek and extraction keep "none" (default arg); same models. Holds. QA spend r2 ~$0.0007.

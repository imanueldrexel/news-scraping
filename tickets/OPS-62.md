# OPS-62 (#538) -- sys135_terkait_lines --check recomputes a stored edition's Terkait line from mentions written after the edition was built
Status: in-qa
Round: 0 / 3
Red commit: 5d515ce
Contract frozen: 2026-11-30

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a stored edition built at time T and a member mention with `created_at` after T, when `--check` recomputes that edition's line, then the mention is not counted and the recomputed line equals the line the code printed at T. | tests/unit/test_ops62_acceptance.py::test_ac1_mention_created_after_the_build_is_not_counted | yes |
| AC2 | unit | Given a mention with `created_at` before T, when the line is recomputed, then the mention is counted (no change to today's result for such rows). | tests/unit/test_ops62_acceptance.py::test_ac2_mention_created_before_the_build_is_counted | yes |
| AC3 | live: `venv\Scripts\python.exe scripts/experiments/sys135_terkait_lines.py --dir digests --label stored --out %TEMP%\ops62.jsonl --check all --min-printed 5` | Given the stored editions up to 2026-11-27, when the check runs, then the 2026-11-27 "BEI suspensi lima saham" line reports `(c) ok`. | live run 2026-11-30: `2026-11-27 stored ok BCAP, BABP, IPTV (c) ok` | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops62_acceptance.py -q`

## Out of scope
- The edition's own Terkait rule (`newsletter_edition.group_members`), which is correct here.
- Criteria (a) and (b) of SYS-135 AC4, and the `--min-printed` floor.
- Replays (`--label replay`).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-11-30 round 0: red 5d515ce. The check recomputes a stored edition from LANDED with mention pairs first created by its generated_at (`_AsBuilt` store wrapper, `_group_news`); older editions and replays unchanged (as-built there dropped 3 never-printed lines, EXPERIMENTS 2026-11-30). Verify 2 passed; tests/unit 5003 passed, 6 skipped; AC3 live: 13/13 hold, 11-27 (c) ok.

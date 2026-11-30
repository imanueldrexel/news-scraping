# OPS-62 (#538) -- sys135_terkait_lines --check recomputes a stored edition's Terkait line from mentions written after the edition was built
Status: qa-passed
Round: 1 / 3
Red commit: 5d515ce
Contract frozen: 2026-11-30

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a stored edition built at time T and a member mention with `created_at` after T, when `--check` recomputes that edition's line, then the mention is not counted and the recomputed line equals the line the code printed at T. | tests/unit/test_ops62_acceptance.py::test_ac1_mention_created_after_the_build_is_not_counted | yes (QA r1: passed; 3/3 mutants killed) |
| AC2 | unit | Given a mention with `created_at` before T, when the line is recomputed, then the mention is counted (no change to today's result for such rows). | tests/unit/test_ops62_acceptance.py::test_ac2_mention_created_before_the_build_is_counted | yes (QA r1: passed; inverted-filter mutant killed) |
| AC3 | live: `venv\Scripts\python.exe scripts/experiments/sys135_terkait_lines.py --dir digests --label stored --out %TEMP%\ops62.jsonl --check all --min-printed 5` | Given the stored editions up to 2026-11-27, when the check runs, then the 2026-11-27 "BEI suspensi lima saham" line reports `(c) ok`. | live run 2026-11-30: `2026-11-27 stored ok BCAP, BABP, IPTV (c) ok` | yes (QA r1: re-run live, 13 of 13 hold, 11-27 `(c) ok`; pre-fix tree FAILs that line) |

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

## QA round 1 (2026-11-30 23:00 WIB, HEAD 0f146dc, impl 0f146dc, red 5d515ce) -- PASS
- Verify: 2 passed (RC=0); `tests/unit`: 5003 passed, 6 skipped, 0 failed. No migration or application DB code changed (one script under `scripts/experiments/`), integration not run.
- Red-test diff (`git diff 5d515ce..HEAD -- tests/unit/test_ops62_acceptance.py`): empty.
- AC1: a mention created after the edition's `generated_at` is not counted; the as-built line is `BABP, IPTV` against `IPTV, BABP` as of now. AC2: a mention created before `generated_at` is counted and equals today's result.
- AC3 (LIVE, the ticket's command, output to the scratchpad): `2026-11-27 stored ok BCAP, BABP, IPTV (c) ok BEI suspensi lima saham atas data free float tak akurat`; 13 of 13 lines hold. Control on the red-commit tree and the same data: `2026-11-27 stored FAIL BCAP, IPTV, BABP (c) printed BCAP, BABP, IPTV`, 12 of 13. The run still exits 1 on `--min-printed 5` (3 printed from 2026-11-24 on): that floor is Out of scope.
- Time basis checked: `entity_mentions.created_at` and `newsletter_digests.generated_at` are both `timestamp without time zone` in a UTC database (the 11-27 edition: generated 2026-11-28 05:08:06, newsletter run 8335 started 05:00), so the comparison is like for like.
- Mutants (scratch copy of HEAD): created_at filter off, filter inverted, as-built never used all killed (1, 2 and 1 red). Survivors, all NITs (no AC names them): LANDED guard removed, replay guard removed (both keep Out-of-scope behaviour that no test pins), and `min(created_at)` -> `max(created_at)` in the SQL (the live run holds 13 of 13 with `max` too; `min` is the right aggregate for "pair first created by T").
- Scope: diff touches `scripts/experiments/sys135_terkait_lines.py` (+33), EXPERIMENTS and the ledger; `newsletter_edition.group_members`, criteria (a)/(b), the floor and replays are unchanged.

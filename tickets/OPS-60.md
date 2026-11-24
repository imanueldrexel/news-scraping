# OPS-60 (#527) -- timeline_r0_draws.py overwrites the committed frozen dev draw (dev_entities.json) on every run, and a later run writes a different dev set
Status: in-qa
Round: 0 / 3
Red commit: fe5dbb1
Contract frozen: 2026-11-25

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given an existing output file whose content differs from the new draw, when the script writes without `--out`, then it exits 2, leaves the file byte for byte unchanged, and prints the sha256 of the existing file and of the new draw. | test_ops60_acceptance.py::test_ac1_a_different_existing_draw_is_refused_unchanged_with_both_sha256 | yes |
| AC2 | unit | Given an existing output file identical to the new draw, when the script writes without `--out`, then it exits 0 and the file is unchanged. | test_ops60_acceptance.py::test_ac2_an_identical_existing_draw_exits_0_unchanged | yes |
| AC3 | unit | Given `--out <path>`, when the script writes, then the draw goes to `<path>`, `reports/timeline_eval/dev_entities.json` is untouched, and an existing `<path>` is refused the same way as in AC1. | test_ops60_acceptance.py::test_ac3_out_writes_elsewhere_and_leaves_the_default_untouched, ::test_ac3_an_existing_different_out_path_is_refused | yes |
| AC4 | unit | Given no output file, when the script writes without `--out`, then it writes `reports/timeline_eval/dev_entities.json` (SYS-243 AC1/AC2 tests stay green). | test_ops60_acceptance.py::test_ac4_no_existing_file_writes_the_default_path + test_sys243_acceptance.py (5) | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops60_acceptance.py tests/unit/test_sys243_acceptance.py -q`

## Out of scope
- Pinning the draw to a date (owner rejected 2026-11-25: merges and splits change IDs anyway).
- Redrawing the dev set, or removing "A" (33102, SYS-235 #508) from it.
- `judge_panel.py`'s anchor window drift (`now() - 60 days`) and its "run the R0 script" message.
- A `--force` overwrite flag.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-11-25 round 0: timeline_r0_draws.py builds the draw in memory; an existing file holding another draw -> exit 2 + both sha256 on stderr, identical -> exit 0 untouched, `--out PATH` same rule. Tests run main() on a fake session + tmp paths and assert the committed draw is untouched. Verify 10 passed; tests/unit 4762 passed, 2 failed (pre-existing test_repo_hygiene).

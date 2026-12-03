# DBT-89 (#580) -- Hash-pinned timeline guides under data/timeline_eval/ get CRLF on a fresh checkout and fail their sha256 check
Status: in-qa
Round: 0 / 3
Red commit: cf8f55e
Contract frozen: 2026-12-04

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given every file under `data/timeline_eval/`, when `git check-attr eol` is read for it, then it is `lf`. | tests/unit/test_dbt89_acceptance.py::test_ac1_every_timeline_guide_is_pinned_eol_lf | yes |
| AC2 | unit | Given `git archive HEAD` extracted to a temp dir, when `data/timeline_eval/moment_case_guide.md` is hashed, then it equals `timeline_r11_ship_bar.CASE_GUIDE_SHA256`. | tests/unit/test_dbt89_acceptance.py::test_ac2_archived_case_guide_hashes_to_the_pinned_sha256 | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_dbt89_acceptance.py -q`

## Out of scope
- Changing the guide's text or its pinned hash; renormalising files outside `data/timeline_eval/`.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-04 dev r1: red cf8f55e; .gitattributes pins data/timeline_eval/** text eol=lf (index and worktree already LF, no renormalise). AC2 reads HEAD's attributes, so it is green only from the fix commit on.

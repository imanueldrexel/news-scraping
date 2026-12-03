# DBT-89 (#580) -- Hash-pinned timeline guides under data/timeline_eval/ get CRLF on a fresh checkout and fail their sha256 check
Status: qa-passed
Round: 1 / 3
Red commit: cf8f55e
Contract frozen: 2026-12-04

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given every file under `data/timeline_eval/`, when `git check-attr eol` is read for it, then it is `lf`. | tests/unit/test_dbt89_acceptance.py::test_ac1_every_timeline_guide_is_pinned_eol_lf | yes (QA r1: 7/7 files eol=lf; mutant red) |
| AC2 | unit | Given `git archive HEAD` extracted to a temp dir, when `data/timeline_eval/moment_case_guide.md` is hashed, then it equals `timeline_r11_ship_bar.CASE_GUIDE_SHA256`. | tests/unit/test_dbt89_acceptance.py::test_ac2_archived_case_guide_hashes_to_the_pinned_sha256 | yes (QA r1: archive + fresh autocrlf clone hash to the pin; mutant red) |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_dbt89_acceptance.py -q`

## Out of scope
- Changing the guide's text or its pinned hash; renormalising files outside `data/timeline_eval/`.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-04 dev r1: red cf8f55e; .gitattributes pins data/timeline_eval/** text eol=lf (index and worktree already LF, no renormalise). AC2 reads HEAD's attributes, so it is green only from the fix commit on.

## QA round 1 (2026-12-04 06:4x WIB, audited f5fa998, fix bdc7dd7, red cf8f55e) -- PASS
- Verify (`ticket.py verify DBT-89`): 2 passed. `tests/unit`: 5053 passed, 6 skipped, 0 failed. No DB code: integration not required (282 passed, 1 skipped for the queue).
- Tampering: `git diff cf8f55e..HEAD -- tests/unit/test_dbt89_acceptance.py` is empty.
- AC1: `git check-attr eol` gives `lf` for all 7 tracked files under `data/timeline_eval/`.
- AC2: `git archive HEAD` copy of `moment_case_guide.md` hashes to `CASE_GUIDE_SHA256` (d18d8db8...). A fresh `git clone` with `core.autocrlf=true` (this machine's setting) checks all 7 guides out with 0 CR bytes, and the case guide hashes to the pin.
- Mutant (scratch clone, the eol line dropped from `.gitattributes` and committed): AC1 and AC2 both red (2 failed); the archived guide then hashes to bed95b0e... (CRLF).
- Out of scope: the diff is `.gitattributes` (+2) and this ledger; no guide text, no pinned hash, nothing outside `data/timeline_eval/`.
- Findings: none. Verdict: PASS.

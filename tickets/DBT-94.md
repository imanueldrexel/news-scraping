# DBT-94 (#632) -- ticker_guide.md checks out CRLF on Windows: its frozen sha256 breaks test_sys278 AC2 in fresh worktrees
Status: qa-passed (round 1, 2026-12-09; issue stays open until imanueldrexel/dbt-94-fix merges to dev)
Round: 1 / 3
Red commit: ac0da9e
Contract frozen: 2026-12-09

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a fresh `git archive` of HEAD extracted with `core.autocrlf=true`, when `data/ticker_eval/ticker_guide.md` is hashed, then its sha256 equals `FROZEN_GUIDE_SHA256` in `scripts/experiments/ticker_e1.py`. | tests/unit/test_dbt94_acceptance.py::test_ac1_archived_guide_under_autocrlf_hashes_to_frozen_sha256 | yes |
| AC2 | unit | Given `.gitattributes`, when `git check-attr eol` is asked about `data/ticker_eval/ticker_guide.md`, then it reports `lf`. | tests/unit/test_dbt94_acceptance.py::test_ac2_ticker_guide_is_pinned_eol_lf | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_dbt94_acceptance.py tests/unit/test_sys278_acceptance.py -q`

## Out of scope
- Re-freezing or rewording the guide or its sha256.
- Other files under `data/` with no sha256 pin.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-09 QA r1 (f96dbc7): verify 6 passed rc 0; tests/unit 5289 passed, 6 skipped, 0 failed; no tampering since ac0da9e (empty diff); dev..HEAD touches only .gitattributes (+2), the acceptance test and this ledger (guide, ticker_e1.py, test_sys278, data/ untouched). check-attr `eol: lf`, ls-files `i/lf w/lf attr/text eol=lf`. AC1 by hand: autocrlf archive of HEAD -> dc825c39... (red ac0da9e -> 535b3057...), fresh autocrlf clone checkout -> dc825c39... Mutant M1 (drop the guide line from .gitattributes, committed in a scratch clone) -> AC1+AC2 red, control 2 passed; scratch removed. No findings. PASS.
- 2026-12-09 dev r1: red ac0da9e (archive hashed 535b3057..., check-attr `unspecified`; test_sys278 AC2 red too), fix 8f083ec adds the one line `data/ticker_eval/ticker_guide.md text eol=lf` to .gitattributes. Guide bytes and pin untouched; working copy refreshed to `i/lf w/lf attr/text eol=lf`, `git diff` of the guide empty. AC1 reads HEAD's attributes, so it is green only from the fix commit on. Verify: 6 passed. tests/unit: 5289 passed, 6 skipped, 0 failed. Branch imanueldrexel/dbt-94-fix (local, not pushed).

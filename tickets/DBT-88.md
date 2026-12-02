# DBT-88 (#576) -- event_card.medoid is O(n^2 d) pure Python: form_moments_topk without a size cap does not finish on dev B
Status: in-qa
Round: 1 / 3
Red commit: d157edd
Contract frozen: 2026-12-03

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given 400 random branches of 3-40 atoms (seeded, 1024-d centroids, every 20th with a duplicated atom and one all-zero centroid), when `event_card.medoid` runs, then it returns the same atom object the pre-change implementation returns (the old code is kept in the test as the oracle). | tests/unit/test_dbt88_acceptance.py::test_ac1_same_atom_as_the_original_on_400_random_branches | yes |
| AC2 | unit | Given three atoms with exactly equal sums, when `medoid` runs, then it returns the first given, and `event_card.build_card` and `event_judge.pair_key` return the same card and key as before for a fixed 6-atom branch (golden values taken at the red commit). | tests/unit/test_dbt88_acceptance.py::test_ac2_exact_ties_go_to_the_first_and_card_and_key_unchanged | yes |
| AC3 | unit | Given a branch of 300 synthetic atoms (1024-d, seeded), when `medoid` runs, then it returns in under 2 s (the old code takes tens of seconds). | tests/unit/test_dbt88_acceptance.py::test_ac3_300_atoms_in_under_2_seconds | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_dbt88_acceptance.py -q`

## Out of scope
- Card facts, vetoes, `TOPK`, `PROPOSAL_MAX_DIST`, size caps on moments, the `linked()` check in `form_moments_topk`.
- SYS-271 (it keeps its own in-script patch; the switch to this fix is a later edit of that script).
- Any change to a verdict cache, a pair key or a prompt.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-03 dev r1: numpy medoid in `event_card.py` (an identity mask stands for `o is not a`, a zero norm is distance 1.0, atoms within TIE_EPS of the least are re-scored by the original sum, so the first given still wins). Red d157edd: AC3 took 13.4 s; after the fix it takes 0.07 s. AC1/AC2 passed at red by construction (old-code oracle and goldens). Verify: 3 passed. tests/unit: 5035 passed, 6 skipped.

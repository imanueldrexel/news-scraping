# SRC-78 (#579) -- IDNTIMES: deny the soft `science` leaf at branch and category level
Status: qa-passed
Round: 1 / 3
Red commit: 5d27493
Contract frozen: 2026-12-03

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given an IDNTIMES index with a `science/sitemap-news.xml` leaf, when `_get_branches` runs, then `science` is not a key, and `category_gate("science", "IDNTIMES") == "deny"` while `category_gate("science", "KOMPAS")` is unchanged. | tests/unit/test_src78_acceptance.py::test_ac1_science_is_not_listed_and_is_denied_for_idntimes_only | yes |
| AC2 | unit | Given the gold fixtures, when `tests/unit/test_label_filter_gold.py` runs, then it passes with the 5 IDNTIMES `science` rows' stratum refreshed to what `assign_stratum` now says, and no other row changed. | tests/unit/test_src78_acceptance.py::test_ac2_science_rows_restratified_and_no_other_row_changed + test_label_filter_gold.py | yes |
| AC3 | live: `venv\Scripts\python.exe scripts/experiments/sample_branch_titles.py --website IDNTIMES --branches science` | Given prod, when it runs, then at least 3 more titles are recorded on this issue and all are soft (a hard one closes this ticket as won't-fix). | 7 more titles on #579 (10 sampled); the T-Rex find was ruled soft by the owner 2026-12-03 | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src78_acceptance.py tests/unit/test_label_filter_gold.py -q`

## Out of scope
- `tech` and `automotive` (mixed in the gold set; the probe decides inside them).
- Deleting stored IDNTIMES `science` rows or articles; retraining the probe.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | -- | AC3's T-Rex ruling is recorded on #579 as the owner's in-session reply, quoted by dev; not an AC change, so taken as given | n/a |

## QA log
- 2026-12-04 r1 (HEAD 2354aaa, fix 4f92234): Verify 50 passed; `tests/unit` 5043 passed, 6 skipped; no DB code/migration, integration not required. Tampering: `git diff 5d27493..HEAD -- tests/unit/test_src78_acceptance.py` empty.
- AC1: IDNTIMES `_get_branches` gives {business, news}; gate science/IDNTIMES=deny, science/KOMPAS=None (same as red), tech/automotive IDNTIMES=None (out of scope untouched). Mutant (drop `science` from SOURCE_SOFT_LEAVES, scratch worktree) -> AC1+AC2 red.
- AC2: the fixtures diff 5d27493..4f92234 is 5 lines per file, exactly 104201/104209 -> soft_save and 104203/104234/104240 -> soft_category. Mutant (red-commit fixtures) -> AC2 and test_stratum_is_consistent red. Probe weights (.npz) untouched; only the sidecar sha/strata n changed.
- AC3: re-ran live; 3 more science titles, all soft (Serati Laut Hitam facts; why pangolins are poached; 7 ant-eating animals); 10 on the issue, all soft (T-Rex ruled soft by the owner).
- Verdict: PASS.

## Dev log (newest first, 1-3 lines per session)
- 2026-12-03 r0 landed: the 19:00 crawl was finished (last row 13:45 UTC), so 7f4d363 was cherry-picked onto `dev` as 4f92234 (`dev` had moved, so ff-only was impossible; the only conflict was EXPERIMENTS.md, kept both). Verify 50 passed; `tests/unit` 5043 passed, 6 skipped.
- 2026-12-03 r0: `science` added to `SOURCE_SOFT_LEAVES["IDNTIMES"]`; 5 gold strata from `assign_stratum`; probe sidecar and embeddings re-keyed by the SRC-42/64 method, metrics unchanged, weights untouched. Lands after the 12-03 19:00 crawl (PM).

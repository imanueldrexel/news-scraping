# SRC-78 (#579) -- IDNTIMES: deny the soft `science` leaf at branch and category level
Status: in-dev
Round: 0 / 3
Red commit: (none yet)
Contract frozen: 2026-12-03

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given an IDNTIMES index with a `science/sitemap-news.xml` leaf, when `_get_branches` runs, then `science` is not a key, and `category_gate("science", "IDNTIMES") == "deny"` while `category_gate("science", "KOMPAS")` is unchanged. | | no |
| AC2 | unit | Given the gold fixtures, when `tests/unit/test_label_filter_gold.py` runs, then it passes with the 5 IDNTIMES `science` rows' stratum refreshed to what `assign_stratum` now says, and no other row changed. | | no |
| AC3 | live: `venv\Scripts\python.exe scripts/experiments/sample_branch_titles.py --website IDNTIMES --branches science` | Given prod, when it runs, then at least 3 more titles are recorded on this issue and all are soft (a hard one closes this ticket as won't-fix). | | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src78_acceptance.py tests/unit/test_label_filter_gold.py -q`

## Out of scope
- `tech` and `automotive` (mixed in the gold set; the probe decides inside them).
- Deleting stored IDNTIMES `science` rows or articles; retraining the probe.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)

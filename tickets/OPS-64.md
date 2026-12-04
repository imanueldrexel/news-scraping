# OPS-64 (#583) -- sample_branch_titles.py prints '(empty sitemap)' for RSS-fed branches (ANTARANEWS): it reads only sitemap <url> entries
Status: qa-passed (closed 2026-12-04)
Round: 1 / 3
Red commit: e1dc264
Contract frozen: 2026-12-04

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a crawler whose branch is an RSS feed with 3 `<item>`s (title, guid, pubDate), when `sample_branch_titles` samples that branch live, then it prints the 3 item titles and never `(empty sitemap)`. | tests/unit/test_ops64_acceptance.py::test_ac1_rss_branch_prints_its_item_titles | yes |
| AC2 | unit | Given a standard Google-news sitemap branch, when it is sampled, then the output is unchanged from today (its `news:title`s). | tests/unit/test_ops64_acceptance.py::test_ac2_google_news_sitemap_branch_unchanged | yes |
| AC3 | live: `venv\Scripts\python.exe scripts/experiments/sample_branch_titles.py --website ANTARANEWS --all-kept` | Given prod, then every kept feed prints 3 titles and none prints `(empty sitemap)`. | live run 2026-12-04: 12 listed, 12 kept, 12 x 3 titles, 0 empty | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops64_acceptance.py -q`

## Out of scope
- Any crawler, the branch list or the filter; `probe_branch_scope.py`.
- Other feed formats (Atom), which no registered source uses.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| -- | 1 | -- | -- | No findings. | -- |

### QA round 1 (2026-12-04, audited 5a7e043) -- PASS
- Verify (`ticket.py verify OPS-64`): 2 passed. `tests/unit`: 5070 passed, 6 skipped (443 s). No DB code or migration, so no `tests/integration`. Tampering: `git diff e1dc264..HEAD -- tests/unit/test_ops64_acceptance.py` is empty.
- AC1 (unit): `from_live` now sends a leaf with `<item>`s and no `<url>` through the crawler's own `_scrape`, the same path as a sub-index (SRC-32). Mutant in a `git archive` copy: the `or leaf.find("item")` branch reverted, and `test_ac1` goes red on its title assertion while `test_ac2` stays green. PASS.
- AC2 (unit): a `<url>` sitemap still takes the old path, and `test_ac2` passes with the three `news:title`s. PASS.
- AC3 (live): QA re-ran `sample_branch_titles.py --website ANTARANEWS --all-kept`. Exit 0, with 12 feeds (dunia-asean … top-news) at 3 titles each and no `(empty sitemap)`. PASS.
- Out of scope: the diff touches only `scripts/experiments/sample_branch_titles.py` and this ledger. No crawler, branch list, filter or `probe_branch_scope.py` changed.

## Dev log (newest first, 1-3 lines per session)
- 2026-12-04: a leaf of RSS `<item>`s (no `<url>`) now goes through the crawler's own `_scrape`, like a sub-index (SRC-32). Red e1dc264 (AC1 red on its assertion, AC2 green guard). Verify 2 passed; tests/unit 5068 passed, 6 skipped; AC3 live 12/12 feeds x 3 titles.

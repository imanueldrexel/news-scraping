# OPS-64 (#583) -- sample_branch_titles.py prints '(empty sitemap)' for RSS-fed branches (ANTARANEWS): it reads only sitemap <url> entries
Status: in-dev
Round: 0 / 3
Red commit: (none yet)
Contract frozen: 2026-12-04

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a crawler whose branch is an RSS feed with 3 `<item>`s (title, guid, pubDate), when `sample_branch_titles` samples that branch live, then it prints the 3 item titles and never `(empty sitemap)`. | | no |
| AC2 | unit | Given a standard Google-news sitemap branch, when it is sampled, then the output is unchanged from today (its `news:title`s). | | no |
| AC3 | live: `venv\Scripts\python.exe scripts/experiments/sample_branch_titles.py --website ANTARANEWS --all-kept` | Given prod, then every kept feed prints 3 titles and none prints `(empty sitemap)`. | | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops64_acceptance.py -q`

## Out of scope
- Any crawler, the branch list or the filter; `probe_branch_scope.py`.
- Other feed formats (Atom), which no registered source uses.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)

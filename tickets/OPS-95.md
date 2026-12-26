# OPS-95 (#734) -- Fast-lane poller does not count a 200 HTML page as a failed fetch
Status: ready-for-qa
Round: 0 / 3
Red commit: 38265f7
Contract frozen: 2026-12-26

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a fast-lane sitemap fetch that returns HTTP 200 with an HTML page, when one poll cycle runs, then `cycle_summary.failed_fetches` counts 1 for that source. | `tests/unit/test_ops95_acceptance.py::test_ac1_*` | no |
| AC2 | unit | Given a fetch that returns HTTP 200 with a valid empty `<urlset/>`, when one poll cycle runs, then `failed_fetches` does not count it. | `tests/unit/test_ops95_acceptance.py::test_ac2_*` | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops95_acceptance.py -q`

## Out of scope
- RSS feeds that are valid XML with no items.
- Alerting on `failed_fetches`.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)

- 2026-12-26 dev: Red 38265f7, Dev 6f032d8. A 200 body that does not parse as XML, or whose root is `html`, is counted in `failed_fetches` (so are an empty or truncated body); the lag script lists it as status 200. One dry-run cycle outside the live poller (in-memory store, scratch log): 311 fetches, all 200, 0 counted. OPS-95/94/93/86 unit tests 34 passed. Takes effect when the poller restarts on the merged code.

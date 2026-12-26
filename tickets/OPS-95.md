# OPS-95 (#734) -- Fast-lane poller does not count a 200 HTML page as a failed fetch
Status: qa-passed
Round: 1 / 3
Red commit: 38265f7
Contract frozen: 2026-12-26

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a fast-lane sitemap fetch that returns HTTP 200 with an HTML page, when one poll cycle runs, then `cycle_summary.failed_fetches` counts 1 for that source. | unit (red at 38265f7); real HTTP server cases | yes |
| AC2 | unit | Given a fetch that returns HTTP 200 with a valid empty `<urlset/>`, when one poll cycle runs, then `failed_fetches` does not count it. | unit; live dry-run cycle 311/311 counted 0 | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops95_acceptance.py -q`

## Out of scope
- RSS feeds that are valid XML with no items.
- Alerting on `failed_fetches`.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| F1 | 1 | FOLLOW-UP | out of AC | a feed the parser cannot read although it is well meant: UTF-8 BOM sent as text/xml without charset, UTF-16, newline before the XML declaration. Read as 0 items before the fix too; now also counted | open, not filed |
| N1 | 1 | NIT | AC1 | no test pins that a bad body still counts as a success for backoff (unchanged by the diff, checked differentially) | noted |

## Dev log (newest first, 1-3 lines per session)

- 2026-12-26 QA r1 PASS (22b5314). Old and new poller give identical items, events, failed_sources and backoff apart from the new count; lag script counts identical on the live log (24 h and 200 h). Mutants 5/6; the survivor is N1.
- 2026-12-26 dev: Red 38265f7, Dev 6f032d8. A 200 body that does not parse as XML, or whose root is `html`, is counted in `failed_fetches` (so are an empty or truncated body); the lag script lists it as status 200. One dry-run cycle outside the live poller (in-memory store, scratch log): 311 fetches, all 200, 0 counted. OPS-95/94/93/86 unit tests 34 passed. Takes effect when the poller restarts on the merged code.

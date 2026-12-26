# OPS-96 (#746) -- Health check reads a sample of only premium pages as PARTIAL
Status: qa-passed
Round: 1 / 3
Red commit: a97998f
Contract frozen: 2026-12-26

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given an outlet whose sampled pages are all premium, when it is checked, then the status is OK and the note gives the premium count. | unit (red at a97998f); real InvestorID crawler on a fake loader | yes |
| AC2 | unit | Given a sample with premium pages and at least one page with a body, when checked, then the premium pages are not counted as failed extractions and the note gives the premium count. | unit; mutants | yes |
| AC3 | unit | Given a sample with no body and at least one page that is empty and not premium, when checked, then the status is PARTIAL, as it is now. | unit; premium + failed fetch and + empty page stay PARTIAL | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops96_acceptance.py -q`

## Out of scope
- Which pages are flagged premium; the sample size; the crawl summary.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | out of AC | `--sample-size 0` now reads OK 0/0 with an empty note (was PARTIAL); manual input only | noted |
| N2 | 1 | NIT | out of AC | an all-premium OK does not say body extraction was not tested, and is not in the Telegram summary | noted |
| N3 | 1 | NIT | AC2 | Verify did not guard the premium count leading the note; added tests/qa/qa_20261226 | covered |

## Dev log (newest first, 1-3 lines per session)

- 2026-12-26 QA r1 PASS (22b5314). All-premium OK 0/0; an empty or unfetched non-premium page is never turned into premium. No live health check run. Mutants 7/8 (1 only by the QA test); the survivor is equivalent.
- 2026-12-26 dev: Red a97998f, Dev 94d9135. Premium previews leave `detail_total` (all premium reads 0/0, OK) and the note starts with their count, whatever the status. A failed fetch or an empty non-premium page is counted as before. OPS-96, health-check, crawler and SRC-101/102 unit files 261 passed. No live health check run.

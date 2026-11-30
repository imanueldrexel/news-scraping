# OPS-38 (#212) -- The daily newsletter is never produced: task=newsletter has no scheduled job (digests/ has 2 files, both hand-run), and one digest needs up to 96 Gemini calls against a 20/day quota
Status: in-dev
Round: 0 / 3
Red commit: (none yet)
Contract frozen: 2026-12-01

## Acceptance criteria (derived from the issue's Done-when; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | ? | the job is registered and documented in OPERATIONS.md; three consecutive daily digests exist with `newsletter_digests` rows and a `crawl_log` row each; the summary line arrives; the summarizer's daily call count fits its quota (no headline-only fallback from 429s), shown on this ticket.; Found in the QA audit of `HANDOFF_2026-09-29.md` (2026-10-03). Related: SYS-40 (#126), OPS-19 (#132), OPS-20 (#136), SYS-39 (#125). | | no |

## Verify
`(none -- dev must add one before the red commit)`

## Out of scope
- (none listed)

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)

# OPS-38 (#212) -- The daily newsletter is never produced: task=newsletter has no scheduled job (digests/ has 2 files, both hand-run), and one digest needs up to 96 Gemini calls against a 20/day quota
Status: qa-passed
Round: 1 / 3
Red commit: n/a (AC1 is live: no unit/integration AC, so no red tests)
Contract frozen: 2026-12-01

## Acceptance criteria (derived from the issue's Done-when; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | live: `venv\Scripts\python.exe scripts/check_newsletter_days.py` (run: 3 consecutive days) | the job is registered and documented in OPERATIONS.md; three consecutive daily digests exist with `newsletter_digests` rows and a `crawl_log` row each; the summary line arrives; the summarizer's daily call count fits its quota (no headline-only fallback from 429s), shown on this ticket.; Found in the QA audit of `HANDOFF_2026-09-29.md` (2026-10-03). Related: SYS-40 (#126), OPS-19 (#132), OPS-20 (#136), SYS-39 (#125). | `scripts/check_newsletter_days.py`: job Enabled + OPERATIONS.md section; for each of the newest 3 consecutive digest days D: a newsletter_digests row with articles and its file on disk, a completed crawl_log row started on D+1 WIB, a run log with `SUMMARY: D:` and no failed Telegram send, `_summaries.stopped` empty and no quota/failed-summary log line, the summarizer's calls vs its daily cap | yes (dev 2026-12-01: PASS for 11-27/28/29, deepseek-v4-flash 142/140/131 calls, cap none, stopped=None; --days 30 FAILs 11-06..08/11-21 stopped=errors, so the check discriminates) |

## Verify
`venv\Scripts\python.exe scripts/check_newsletter_days.py`

## Out of scope
- (none listed)

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | - | `SEND_FAILURES` in check_newsletter_days.py lacks `Failed to send Telegram message/document` (notify_telegram.py:248,292), so a failed reader message/PDF would not fail the check; the 3 logs show `Reader message sent` and `PDF sent`. Not filed. | noted |
| N2 | 1 | NIT | - | OPERATIONS.md still says "Done-when evidence still to come". Not filed. | noted |

## QA log
- 2026-12-01 round 1: PASS. Verify exit 0 (days 11-28..30: digest rows, completed crawl_log #8475/#8617/#8761, SUMMARY lines + `Reader message sent` + `PDF sent`, 89/90, 90/90, 96/96 summarized, stopped=None, deepseek has no cap). Mutants: wrong task name -> job FAIL; empty LOG_DIR -> no summary log found; `--days 30` -> FAILs on 11-01/02/06/07/08/10/14/21 (real past gaps). tests/unit 5010 passed, 6 skipped. c434d2b adds one read-only script, no DB code or migration, so integration not run. No red commit (live AC).

## Dev log (newest first, 1-3 lines per session)
- 2026-12-01: contract derived (AC1 live, run: 3); added scripts/check_newsletter_days.py (read-only) as Verify; PASS on 11-27..11-29. Code itself shipped 2026-10-04, job registered 12:00. Unit 5010 passed, 6 skipped.

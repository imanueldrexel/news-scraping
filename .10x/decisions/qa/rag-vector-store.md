# QA: rag-vector-store (ADR-040, tracker #596)

## 2026-12-06: SYS-285 PASS closed (FTS p95 381.5 ms live); SYS-284 HELD (AC5 nightlies); OPS-65 HELD (AC3, AC4)

### OPS-65 (#595): what is left, and the risks

| AC | State | What closes it |
|---|---|---|
| AC1, AC2 (unit) | pass (round-1 review) | -- |
| AC3 (run: 2) | run 1 ok: `crawl_log` 9476, 12-06 07:00, `peak_total_gb=36.24`, 147 samples | the 12-07 07:00 `crawl_memory` row, and the 05:30 health checks of 12-07 and 12-08 printing the AC2 line |
| AC4 (live) | UNVERIFIED: never run right after a 07:00 crawl | `time_first_query_after_crawl.py` straight after the 12-07 07:00 crawl, logged in EXPERIMENTS |

**Gap 1: the health check's "prints" leaves no trace QA can read.**
- `run_scheduled_health_check.py:220-222` prints and logs the trigger line to stdout/stderr.
- The scheduled task runs `python.exe run_scheduled_health_check.py` with no redirect and no file handler.
- The line reaches Telegram only when `decide_notification` sends (`:249`); delta-first, so not every day.
- So AC3's second half can only be seen on the owner's phone, and only on alert days. That is an owner hand check, which ADR-035 does not allow.
- The fix is dev's, before 12-07 05:30: persist the line, e.g. a `logs/scheduled_health_<date>.log`. The other scheduled scripts already do this.

**Gap 2: AC4's Given is fragile.** The point of AC4 is the page-in after a crawl, so the run needs:
- a web process that was already running before 07:00;
- no other FAISS load or restart between the crawl's end and the run.

The SYS-285 web restart must therefore happen *before* the 12-07 07:00 crawl, not after it. A restart after the crawl measures a cold start instead.

The crawl ends at a variable time (12-06: 08:18 WIB). A one-off QA runner that waits for `.scheduled_crawl.lock` to clear and then runs the script with a log removes the need to be at the desk.

**Owner decision (not a QA gate):** the ADR-040 trigger is MET on the first sample: 36.24 GB peak against 25.1 GB.

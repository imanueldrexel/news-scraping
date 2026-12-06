# qa-queue-flow — PM decisions

## 2026-12-06: `status: qa-held` (OPS-66 #601), owner agreed
- **Problem:** dev's cap (6 tickets labelled `status: ready-for-qa`) counts HELD tickets. A HELD ticket has passed its code ACs and waits only for the calendar (`run: N`, owner, a scheduled `live:` run). On 2026-12-06 all 5 tickets in the queue were HELD (SYS-263 to 12-13, OPS-65 to 12-08, SRC-79 and SYS-284 to 12-09, SYS-135 starved since 11-22). Dev was blocked with nothing left to review.
- **Who:** dev sessions (blocked by the cap) and the owner (whose released work waits behind it).
- **Decision:**
  - `qa-held` goes next to `ready-for-qa`, so the ticket never leaves QA's list;
  - the cap counts awaiting review only;
  - the ledger carries `Held until: <date> (<what>)`, and `/qa-issue` lists the due ones first;
  - PASS removes both labels, BLOCKED swaps both for `qa-failed`, and HELD again moves the date.
- **Success:**
  - `ticket.py show` prints `ready-for-qa queue: N (awaiting review M, held K)`;
  - `ticket.py held --check` exits 0 on prod labels;
  - no dev stop while M < 6.
- **Not building:**
  - a scheduled job that moves labels;
  - a change to the cap's value;
  - a ruling on SYS-135's starved AC4.
- **Priority:** P1 for the process, because every ticket now carries a scheduled-run AC and the cap would stop dev every week.
- **Risk:** a held ticket is forgotten. The mitigation is the `held` listing at each QA start and `--check`.
- **Also 2026-12-06:** the owner released SYS-285 #594. Dev built it (`e3feb26`, ready-for-qa); its prod migration is approved for after the 07:00 crawl.

## 2026-12-06 (owner): OPS-66 released
- **Released (owner, 2026-12-06):** **OPS-66 #601** (`status: ready-for-dev`, ledger `tickets/OPS-66.md`). Dev #1 before `SYS-289` #600 so AC4 migrates the 5 HELD tickets (`OPS-65`, `SYS-284`, `SRC-79`, `SYS-263`, `SYS-135`) to `status: qa-held` and clears the awaiting-review cap.

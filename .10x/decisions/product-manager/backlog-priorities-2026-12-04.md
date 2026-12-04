# Backlog priorities — 2026-12-04 (PM)

## State
- **Nothing is `ready-for-dev`.** SRC-73/74/78, SYS-260/261/262/273, #577 are closed.
- **Ready-for-qa queue: 6 = the dev cap.** Every one is HELD on the clock or the owner, not on dev:
  - SRC-75 #573, SRC-76 #574, SRC-77 #575: AC4 = the 2026-12-04 19:00 WIB crawl.
  - SYS-259 #549: AC4 = 3 clean nightly timeline runs (count from 12-03).
  - SYS-135 #312: AC4 = 2 more code-printed Terkait lines (~12-08).
  - SYS-263 #553: AC4 = the owner's SumoPod balance statement (>= $10), which unlocks AC2 (history run); AC5 = Sunday monitor rows 12-06 and 12-13.
- Note: SRC-75/76/77 landed together before one crawl; the 12-03 handoff asked for one widening per run and listed them unreleased. Each AC4 reads its own source's `crawl_log` row, so the measurement still holds.

## Recommendation (awaiting owner)
1. **Today: dev takes nothing new** (cap rule). After the 19:00 crawl the queue should drop to 3.
2. **Owner, one line:** the SumoPod balance for SYS-263 AC4. It is the only held item a person can clear.
3. **Next release, filler (P3 bug, no carryover):** OPS-64 #583, `sample_branch_titles.py` reads RSS items. Small; every SRC AC3 relies on that tool.
4. **Next release, main lane (P1): ticker-news gates.** The owner put ticker-news after the timeline lane, and timeline builds 1-4 are closed.
   - **E2 (listing lag):** the data exists (`reports/sitemap_freshness_2026-11-30/12-01.json`, untracked) but has no write-up or verdict. Market-hours p90 in minutes, 11-30 / 12-01: KOMPAS 8.0/7.1, CNBC 9.9/7.9, KONTAN 12.8/11.6, IDXCHANNEL 14.8/12.9, BERITASATU 15.0/14.0: all pass the 30-minute bar. **WARTAEKONOMI fails** (1,160/429). **EMITENNEWS and INVESTORID produced no rows.** Whether E2 passes depends on these portals' share of company headlines (bar: >= 80%).
   - **E1 (tier-A ticker precision LB >= 0.95, recall >= 0.75, badges LB >= 0.95):** no ticket yet. It is the P0 gate before any build.
   - PM proposes one ticket per gate: E2 write-up (a $0 analysis of the existing JSON plus a headline-share query) first, then E1 research on a dev draw with the OPS-53 panel.

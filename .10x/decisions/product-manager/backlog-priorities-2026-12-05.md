# Backlog priorities — 2026-12-05 (what the dev takes next)

**Asked:** which ticket should the dev do next?

## State
- Nothing is `ready-for-dev`. QA queue 4 (cap 6), all HELD on the clock or the owner: SRC-79 #587 (polls 12-07/12-08), SYS-259 #549 (nights), SYS-263 #553, SYS-135 #312 (~12-08). The dev may start one.
- SYS-277 #585 closed: E1 FAIL; the owner picked the method search (arms A + B, B preferred, <= $3, held-out n = 300 in T2). **The method-search ticket is not filed yet** (PM's open item from the architect's handoff).
- The /entitas revamp (SYS-279..282) shipped and passed QA today. Its one open follow-up is **SYS-283 #592** (P2 bug): cold-buffer p95 1090.6 ms, max 3.9 s, against the 1 s budget.

## Recommendation (awaiting owner release)
1. **Dev now: SYS-283 #592.**
   - It is the only filed, bounded and unblocked ticket, and costs $0.
   - It is a P2 bug on a page that shipped today (no-bug-carryover rule).
   - AC1 (`--per-query`) names the slow query before any fix.
   - **Guardrail:** AC2 needs a Postgres container restart to get cold buffers. Do it only outside the 07:00 / 12:00 / 19:00 runs and the 21:00 nightly (SYS-259 AC4 counts nights). Take a backup first.
2. **PM in parallel:** file the ticker-news method-search ticket (E1 arms A + B, dev draw only, <= $3, winner rule <= 1/150 failures and recall >= 0.78). Amend T2's held-out AC to n = 300. This is the P1 revenue path, so it is the dev's next ticket once released.
3. **Hold SYS-278 #586 (E1b badges).** It measures badges on top of the tier-A tagger, which the method search is about to change. Running it now risks ~$1.50 for a re-measure. Release it after the method search picks its arm.
4. **Not now:** SRC-71/SRC-56 (Cloudflare, P3, no fix path), DBT-87, the NLI/arc research backlog.

## Why this order
Ticker-news is the P1 lane, but its next unit of dev work does not exist as a ticket yet. SYS-283 is small and self-contained, and it fills that gap without touching the ticker files.

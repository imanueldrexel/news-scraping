# scraper-scope: QA closure of SRC-34 (2026-12-02)

**Question:** is it safe to close SRC-34 #124 now that SRC-39 #133 is the scope ticket?

**Check (code and tickets, no live probe):**
- SRC-34 had no ledger (`tickets/SRC-34.md` absent), no acceptance criteria, and its Done-when was 3 of ~7 met (09-29 dev check, unchanged).
- Each of its nine sources has a home: IDNTIMES SRC-73 #571, SUARA SRC-74 #572, INEWS SRC-75 #573, ANTARANEWS SRC-76 #574, MERDEKA SRC-70 #568, VIVA done (SRC-33), LIPUTAN6 SRC-69 #567 (pattern repair only).
- **Gap found:** LIPUTAN6's widening, and TEMPO's and TIRTO's, had no ticket. Closing would have lost them.

**Action:** filed SRC-77 #575 (LIPUTAN6 widening, after SRC-69). TEMPO and TIRTO widening are recorded on SRC-39 as explicitly declined until SRC-56 #205 and SRC-71 #569 close, which is the form SRC-39's Done-when accepts. Commented on #133 and #124, then closed #124 as **not planned** (superseded), not "completed", so it does not read as a passed ticket.

**Not verified:** the 09-23 leaf inventory (SRC-77's `islami`/`hot`/`on-off` decisions rely on it; the ticket tells dev to re-probe). No live probe was run.

**Follow-up (not done):** `CLAUDE.md` (intro) and `PRD.md:20` still say "being widened (SRC-34 #124)". Update them to point at SRC-39 when next touched.

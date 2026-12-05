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

## 2026-12-05 (later): owner asked for up to 5 tickets, including SYS-283
Proposed set, in order (awaiting owner release):
1. **SYS-283 #592**: P2 bug, $0, as above.
2. **Ticker method search (E1 arms A + B)**: P1, <= $3. Not filed yet; PM files it now. It is the revenue lane's only next step.
3. **SYS-41 #127, finished in bounded form**: P1, $0. ADR-040's 2026-12-05 measurements (2.3M L2 chunks, NEWS_L2 3.5 GB + 1.5 GB pkl + .bak = ~10 GB on disk, 75-85 s cold reload, 378 ms per flat search, OOM at ~10M chunks in ~10 months) already answer most of its "Done when". What is left: put the projection table in EXPERIMENTS, add index bytes + load time to the daily health output, and record the decision as ADR-040 (owner approves). The Qdrant build is **not** in this set; it waits for the owner's ADR-040 decision and is filed after it.
4. **DBT-74 #346**: P2, $0. The 12:00 newsletter job loads NEWS_L2 (~5 GB), e5-large (2.2 GB) and the extractor to write one newsletter, which uses only MiniLM + NEWS_L1. This is the cheapest memory relief on a host the widened crawl now loads harder, and it shrinks the composition root ADR-040's port will touch. Convert it to bounded ACs first (legacy Done-when).
5. **SYS-278 #586, released behind #2**: start it only after the method search picks its arm. If the owner wants slot 5 busy now instead: OPS-18 #123, re-scoped to the OPS-53 judge panel, because the widened sources (SUARA, IDNTIMES, INEWS, ANTARANEWS, LIPUTAN6) are categories the probe was not trained on. Re-scoping it is a PM rewrite first.

Not in the set: DBT-87 (Python 3.12: large, and it should follow the ADR-040 decision, since qdrant-client/onnxruntime pins may force it); SYS-74 (the digest is the archive now; arcs are the product); SRC-71/SRC-56 (Cloudflare, no path); the NLI/arc research.

QA load: 4 HELD + 5 = 9, over the cap of 6. The 4 held tickets are waiting on dates, not on QA work, and #5 is sequenced, so at most 4 tickets are active at once. Releasing over the cap is the owner's call.

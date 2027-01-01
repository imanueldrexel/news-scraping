# ADR-039: /entitas "ramai dibahas" ranks by burst against the prior 28 days, floor 20, one name per story

**Status:** accepted (SYS-265 QA PASS 2026-12-01; build ticket SYS-267 #559 released 2026-12-02) · **Deciders:** owner · **Ticket:** SYS-265 (#557)

## Context
- `entity_pages.trending` ranks by 7-day distinct-article count, so standing names (Prabowo 2,992, Polri, MPR, DPR) fill the list. The owner wants it replaced by a *rising* list, not a second strip.
- Literal TF-IDF `r7 * ln(N/df)` keeps 8-9 of the raw top 10 on every weekly snapshot (2026-11-10 .. 12-01): rejected.
- A burst against 83 days found new names but cost 1,240 ms p95 on prod (bar 500 ms) and put three spellings of one story in the top 10.

## Decision
1. **Score:** `ln(((r7+1)/7) / ((base+1)/28)) * ln(1 + r7)`, `r7` = distinct articles naming the entity in the last 7 days, `base` = in the 28 days before. The log factor weights volume, so 3 new mentions do not outrank 230.
2. **Floor:** `r7 >= 20`. The top 10 is identical for floors 3-20; the floor only bounds the base lookups (765 candidates) and so latency.
3. **Eligibility:** unchanged (`entity_pages._eligible`: PERSON/ORGANIZATION, credited sources and initials-only persons out), applied before the cut.
4. **Dedupe:** over the 40 best eligible candidates, two are one story when `comentions._contained` holds on their normalised names (name variants share no article, so no article test is asked) or they share >= 70% of the smaller one's last-7-day articles. The best scored of a cluster is shown; the merged clusters are listed in the report.
5. **Query:** one statement, `SET LOCAL jit = off` first (JIT compile was ~800 ms of 1,380 ms), `entity_mentions` last-7-day grouped count, then a lateral index-only base count (`idx_mentions_entity_posted`) for the candidates over the floor. p95 381 ms over 20 unseen windows.

## Consequences
- The list shows entities new to the news (incident names, local institutions) rather than office-holders; that is what "rising" measures. A name with no mention in the base window scores on volume alone.
- Residuals measured: two spellings with no shared article and no containment ("SMAN 7 Kota Malang" / "SMA Negeri 7 Kota Malang") both stay (max 2 of 10); single linkage can chain a story's cast into one cluster, which hides names.
- The build must read the base window through the same index and keep JIT off; a longer base window is the cost lever (83 days: 1,240 ms, 56: 595 ms, 28: 381 ms).
- Shared buffers could not be flushed read-only: the timing is for an unseen window and a fresh session, not a cold disk.

## Amendment 2026-12-28 (SYS-367 #765): the rising list is off the pages

Owner approved (2026-12-28, item 157, event e3022). `/` and `/entitas` no longer show the rising heading, tab or chips, `/` runs no rising query, and `/entitas` opens on the `emiten` tab. The ranking above stays in `entity_pages.py` with its tests; no page calls it.

# Backlog priorities, 2026-11-30 (night)

Context: QA closed SYS-264 #554, SRC-66 #547, OPS-62 #538 and SRC-67 #555 (all PASS). Production repairs done: crawl_log 8675 shifted 20,565 DETIK sitemaps by -7 h; the DETIK entity_mentions mismatch count is 0. The ready-for-qa queue is 4 (SYS-259, SYS-255, SYS-235, SYS-135), all waiting on nights, held ACs or a QA round, none on dev.

## Owner decision (2026-11-30 night): SRC-68 tonight, then SYS-260
1. **SRC-68 #556** (P3, filed by QA of SRC-66): the DETIK vectors in NEWS_L1 (3,576) and NEWS_L2 (24,603) still carry the next day's `posted_at`. No code: `scripts/repair_faiss_posted_at.py --all-mismatches --apply` backs up both indexes itself and refuses under the run lock. Run it tonight, before the 07:00 crawl. Why now: the story-thread finder (`l1_search.py`) reads these dates, and the window without a crawl closes at 07:00.
2. **SYS-260 #550** (P1, timeline build 2/5): the owner's evening "skip for now" is lifted. It is the main lane; SYS-261..263 follow in strict order, each after the one before is QA-passed.

## Not released, and why
- **DBT-87 #548** (venv upgrade): needs a quiet window; it blocks ticker-news later, not now.
- **Ticker-news T1** (research E1 + E5): filed after E2's second day (2026-12-01).
- **SRC-56 #205** (TEMPO): an owner decision (retire or keep waiting), not dev work.
- **The 1,855 existing initials-only PERSON entities** (SYS-235 Out of scope): a separate owner-approved cleanup, not yet asked for.

## Success
- SRC-68: a re-run of the script prints 0 documents for both indexes; the chunk row count and each index's vector count are unchanged.
- SYS-260 reaches ready-for-qa while the queue stays under 6.

## 2026-12-01 (early): SYS-260 in dev; tracker cleanup; what to close next
- **SYS-260 #550 is in dev** (owner): red commit d7db27b, implementation ccc1c85; ledger `tickets/SYS-260.md`. The issue stays `status: ready-for-dev` until dev hands it to QA (there is no in-dev label). The Stop hook was armed before the red commit existed, so its first three blocks were "test file not found", not a code failure.
- **SRC-68 #556**: QA round 1 PASS, closed (56320cc).
- **Trackers closed (owner, 2026-11-30):** #25, #56, #244, #272, every linked issue closed. Open: #336 (SYS-150 #340, DBT-74 #346) and #315 (SYS-135 #312).
- **Ready-for-qa queue: 4** (SYS-235 #508, SYS-255 #542, SYS-259 #549, SYS-135 #312). SYS-260 makes 5; adding OPS-38 would make 6, the dev cap.

### Next to close (QA work; only QA closes)
1. **SYS-255 #542**: only AC5 was open and the owner answered it 2026-11-29 (option B, E1 = KILL). One QA round.
2. **#539** (QA blocker on SYS-235): fixed in aa7dd72, QA probe 18/18 in check 3; close it. SYS-235 #508 AC3 is readable after 2026-12-01 19:33 UTC (02:33 WIB 12-02).
3. **SYS-259 #549**: AC4 after three `completed` timeline nights, earliest 2026-12-03.
4. **SYS-135 #312**: AC4 held to about 2026-12-08.
5. **OPS-38 #212** (stale): the 12:00 newsletter has run daily since 2026-10-05 (`digests/*-ringkas.md` through 11-29). Needs a dev evidence line + `ready-for-qa`, then QA closes. Low value, do it when the queue has room.

### Owner decisions waiting
- SRC-40 #134 (BATAMPOS re-evaluate, untouched since 09-20): close as not planned?
- SRC-34 #124 / SRC-39 #133: eight crawlers still on finance leaves (09-29 check); not scheduled.
- SRC-56 #205 (TEMPO): retire or keep waiting.

## 2026-12-01: owner released OPS-38 and #539 to dev
- **OPS-38 #212** `status: ready-for-dev`; ledger `tickets/OPS-38.md` (legacy: one criterion derived from the Done-when, no Verify yet; dev adds one before the red commit). Expected work is evidence, not code: the 12:00 job has run daily since 2026-10-05.
- **#539** (SYS-235 B1) `status: ready-for-dev`. No own ledger (`ticket.py init` refuses a QA defect without AC/Done-when); it is tracked as B1 in `tickets/SYS-235.md`. Note: the fix is already in (aa7dd72) and QA check 3 verified it (probe 18/18), so dev has nothing left to build unless QA reopens it; the close is QA's.
- SRC-68 #556 confirmed closed (QA PASS 56320cc).
- **Later 2026-12-01 (owner):** #539 closed directly instead of going through dev: the fix (aa7dd72) was already verified by QA check 3 (probe 18/18). SYS-235 #508 stays `ready-for-qa` for AC3 (after 2026-12-01 19:33 UTC).

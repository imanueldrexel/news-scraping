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

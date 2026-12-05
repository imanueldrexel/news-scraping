# rag-vector-store — CTO review of ADR-040 (draft 4)

## 2026-12-05: strategic review

**Verdict: approve, re-sequenced.**
- Ship Phase 0 now.
- Start Phases 1–2 by memory, not by calendar.
- Split Phase 3 (ONNX) into its own decision.

### Is it worth doing?
- **Cost of staying put:** about 15 tickets of scar tissue (DBT-10, OPS-04, OPS-26/31, DBT-43, SYS-53/56/60/64, DBT-16, SYS-91/92, SYS-141, DBT-74), and a RAM ceiling that is already biting.
  - The live web process commits 16.6 GB, and 12.9 GB of 31.4 GB is free with no crawl running.
  - The host's reaper has killed runs that overlapped the 07:00 crawl.
- **Cost of the change:** $0 licence, one container on the Docker host Postgres already uses, and roughly 10–12 bounded tickets:
  - Phase 0: 1–2;
  - Phase 1: about 4 (container + snapshots, port, backfill, outbox);
  - Phase 2: 3–4, including the script fleet and DBT-43;
  - Phase 3: 2.
- **Not resume-driven:** the boring alternative (FAISS IVF-SQ8 with IDMap and mmap) fixes RAM but keeps the multi-process file contention, which is the actual source of the incidents. A server is the smallest thing that removes it.
- **Reversible** until `NEWS_L1/L2` are retired, and that retirement is gated by a restore drill.

### Sequencing against the business
- **The revenue lane comes first** (ticker-news, ADR-037). Its fast lane never writes the corpus and does not depend on FAISS, so the two do not block each other.
- **Phase 0 now, as one or two P2 tickets.** It removes the most-felt pain, the 5.8 s cold-word spikes and slow FTS, at $0, and it touches only SQL. It is independent of the Qdrant decision.
- **Phases 1–2: trigger = memory, not chunk count.** Start when the measured peak commit of web + crawler during the 07:00 crawl exceeds ~80% of RAM, or when a scheduled run is reaped once more.
  - The architect's finding 5 suggests that is already true. If the measurement confirms it, Phases 1–2 come right after the ticker method search, not "later".
  - PM's current plan for SYS-41 is "numbers + health bytes/load time, no Qdrant build". Keep that, and add the peak-commit measurement to it, so the trigger is a number on the health line.
- **Phase 3 (ONNX) is its own ADR or ticket.** Phase 2 alone removes about 10–16 GB from the web process. ONNX then buys a 22 s → fast cold start and part of `_about_first`; neither is user-felt today. Do it only if the whole-search gate misses after Phase 2.

### Risks I accept / do not accept
- **Accept:** a second stateful service, because snapshots leave WSL2 and the restore drill is timed.
- **Accept:** cold FTS stays at seconds. It is honest in the ADR.
- **Do not accept:** a silent dense outage. FTS-only degradation must show on `/api/health` and the Telegram line (architect finding 4).
- **Do not accept:** gates that fail for reasons outside the change (architect finding 6). Fix them before the tickets are written, or QA will reach needs-decision on them.

### Owner decisions needed
1. Approve ADR-040 with the architect's nine changes (draft 5).
2. Approve Phase 0 as tickets now.
3. Approve the memory trigger for Phases 1–2, and the Phase 3 split.

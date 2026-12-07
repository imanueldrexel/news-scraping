# rag-vector-store -- PM

## 2026-12-07: Phase 1 go, interleaved with T2 (owner)
- **Question (owner):** Phase 0 is built, but SYS-284 and OPS-65 are still `qa-held`. Do we move to Phase 1?
- **Answer: yes. The held ACs do not gate Phase 1; the memory trigger does, and it is met.**
  - OPS-65's trigger reading is on prod: `crawl_log` 9476, the 12-06 07:00 crawl, `peak_total_gb=36.24` against `25.1` (+11 GB, and above the 31.37 GB of visible RAM, so the host paged). Its open ACs are the health line's second print (AC3) and the page-in timing (AC4, not gated).
  - SYS-284's open AC5 is 3 nightly lexeme builds (run 1 of 3: row 9535, 586,566 lexemes, 12-06 21:17 WIB). Lexical search stays in Postgres; nothing in Phase 1 depends on it.
- **Condition before filing:** a second reading. The `crawl_memory` row of the **12-07 07:00** crawl must also show `peak_total_gb > 25.1`. If it does not, PM stops and asks the owner; nothing is filed on one sample.
- **Sequencing (owner, 2026-12-07: "Interleave"):**
  1. SYS-289 #600 (already released) stays first.
  2. Ticker-news T2 (the `ticker_tagger` build, held-out AC in `ticker-news.md`) is filed and released next: the revenue lane stays first.
  3. P1-a (Qdrant container, named volume, snapshots copied out of WSL2, restore drill; infra only, $0) is filed and released **beside T2**.
  4. P1-b (port + both adapters + one-writer test) -> P1-c (queue migration + reconciler + `reconcile_index.py` + crawl wiring) -> P1-d (backfill, three counts) after T2, then P2-a..c.
- **What we commit to:** Phases 1 and 2 as **one lane of about 7 tickets**. Phase 1 alone frees no memory and adds some (Qdrant ~1.5 GB, FAISS still written, the backfill reads 2.3M vectors). The relief arrives only at the P2-b/P2-c cutover.
- **Requirements added for the tickets (PM):**
  - **Lane success measure:** after P2-c, OPS-65's line reads `ADR-040 trigger: not met` on 3 consecutive 07:00 crawls. This covers the crawler as well as the web; ADR-040 gates only web commit `<= 3 GB`.
    - Why: the crawler, not the web, is the larger half: `peak_crawl_gb=22.46` against the ADR's ~10 GB estimate (`peak_web_gb=13.78`). P2-a/P2-b report the crawler's peak before and after, so the cause of the 22 GB is known (the reload's two-copy peak is the leading guess).
  - **P1-a:** a `.wslconfig` cap that leaves room for Qdrant, plus the measured free RAM with the container up and no crawl.
  - **P1-d:** the backfill refuses to run while `.scheduled_crawl.lock` is held, and is not started inside the 07:00 or 19:00 crawl windows (the reaper risk).
- **Not building:** ONNX (split out), sparse lexical search, the PG 17 upgrade, the `sitemaps` join lever (only if prod FTS p95 > 500 ms).
- **Risks and early warnings:**
  - The 12-07 reading lands under 25.1 GB, meaning 12-06 was an outlier. Caught by the filing condition above.
  - Phase 1's extra memory tips a 07:00 run into the reaper before Phase 2 lands. Watch OPS-65's line and `crawl_log` for runs left `started`.
  - The revenue lane slips because P1 work crowds it. Only P1-a runs beside T2; P1-b..d wait for T2.

## 2026-12-07 (PM): second reading MET (row 9620, 34.35 / 25.1 GB); Phase 1 filed, P1-a released
- **Filing condition met:** `crawl_log` row **9620** (12-07 07:00 WIB) recorded `peak_total_gb=34.35 peak_crawl_gb=20.67 peak_web_gb=13.69 samples=147` (`> 25.1 GB` for the second consecutive day after row `9476`'s `36.24 GB`).
- **Filed and released beside T2 (`SYS-291 #603`):** **OPS-67 #604** (P1-a: Qdrant container, `.wslconfig` memory headroom, out-of-WSL2 snapshots, restore drill; `status: ready-for-dev`, ledger `tickets/OPS-67.md`).
- **Filed, unreleased (waiting on `SYS-291`):**
  - **SYS-292 #605** (P1-b: `ChunkSearchRepository` port, Qdrant + read-only FAISS adapters, `test_vector_writer_guard.py`);
  - **SYS-293 #606** (P1-c: `chunk_index_queue` migration, reconciler, `scripts/reconcile_index.py`, dual-write crawl wiring);
  - **SYS-294 #607** (P1-d: backfill from FAISS `reconstruct()` with three counts, unmapped re-embed, lock/window guard).
- **Tracker `#596`** updated with all Phase 1 IDs and order.

## 2026-12-07 (later, PM): OPS-67 + SYS-291 PASS; SYS-292 (P1-b) released
- **Completed:** `OPS-67 #604` (P1-a, QA PASS/closed `31241d7`: 200/200 restore drill in `1.2 s`, `.wslconfig` 16 GB) and `SYS-291 #603` (T2, QA PASS/closed `7b68445`).
- **Released (owner, 2026-12-07):** **SYS-292 #605** (P1-b: `ChunkSearchRepository` port, Qdrant + read-only FAISS adapters, `test_vector_writer_guard.py`; `status: ready-for-dev`, ledger `tickets/SYS-292.md`).
- **Still unreleased (waiting behind `SYS-292`):** `SYS-293 #606` (P1-c) → `SYS-294 #607` (P1-d) → Phase 2.
- **Tracker `#596`** updated.

## 2026-12-07 (night, PM): SYS-292 PASS; SYS-293 (P1-c) released
- **Completed:** `SYS-292 #605` (P1-b, QA PASS/closed `f8b771e`: `ChunkSearchRepository` port, Qdrant + read-only FAISS adapters, `test_vector_writer_guard.py`).
- **Released (owner, 2026-12-07):** **SYS-293 #606** (P1-c: `chunk_index_queue` migration, single reconciler, `scripts/reconcile_index.py`, dual-write crawl wiring; `status: ready-for-dev`, ledger `tickets/SYS-293.md`). DBT-22: verified `scripts/backup_db.py` dump + owner approval required before prod migration for AC5.
- **Still unreleased (waiting behind `SYS-293`):** `SYS-294 #607` (P1-d) → Phase 2.
- **Tracker `#596`** updated.

## 2026-12-08 (PM): SYS-293 prod migrated; SYS-298 (P2) released ahead of P1-d
- **SYS-293 #606 rollout (`5cdbdaf`):** B1 `#611` fixed (`f32f6e9`), prod backup + `migrate_chunk_index_queue.sql` applied at `01:11 WIB` (owner-approved); `status: ready-for-qa` round 2 + AC5 on `12-08 07:00` crawl.
- **Released (owner, 2026-12-08):** **SYS-298 #612** (P2 bug: scheduled crawl drains only this run's saved/SYS-54 chunk ids instead of the whole queue inline; `status: ready-for-dev`, ledger `tickets/SYS-298.md`), landing ahead of `SYS-294 #607` (P1-d).
- **Tracker `#596`** updated.

## 2026-12-05: ADR-040 lane filed (tracker #596)
- **Problem:** Tanya Berita readers hit `50-80 s` reload stalls, `5.8 s` cold-word spikes and `1.5-6 s` slow queries. The host runs near its memory limit (the idle web process commits 16.64 GB), and scheduled runs get reaped.
- **Decision (owner, 2026-12-05):** ADR-040 draft 5 is accepted.
  - Phase 0 now.
  - Phases 1-2 (Qdrant) only when the memory trigger is met.
  - The ONNX encoder is split out.
- **Tickets, not one per phase:** each ticket is a bounded behaviour that QA can check on its own. Only what can start now is filed; later tickets wait for their trigger, so their criteria are not written against numbers that may change.

| ticket | P | status |
|---|---|---|
| SYS-284 #593: cold DocFrequency from a nightly lexeme table, `< 5 ms` | P2 | released 2026-12-05 (owner), ledger `tickets/SYS-284.md` |
| SYS-285 #594: FTS JIT off + L2 partial GIN + parallel retrievers, warm p95 `< 450 ms`, top-5 unchanged | P2 | filed, not released |
| OPS-65 #595: web + crawler peak commit during the 07:00 crawl on the health line (trigger `25.1 GB`); page-in measurement | P2 | released 2026-12-05 (owner), ledger `tickets/OPS-65.md` |
| P1-a..d, P2-a..c | -- | outline on tracker #596; filed when OPS-65 reports MET |

- **Success:** the Phase 0 gates (SYS-284 AC4, SYS-285 AC4) and no card change (SYS-285 AC5); the trigger line prints daily.
- **Not building now:** Qdrant, the port, FAISS retirement, ONNX, sparse lexical search, the PG 17 upgrade.
- **Order:** SYS-283 -> ticker method search -> SYS-284/285/OPS-65. The three may run beside the method search if the owner releases them; the QA queue is 4 of 6.
- **Risk:** SYS-285's partial GIN build on 2.3M rows needs a backup and an owner-approved prod migration (DBT-22).
- **SYS-41 #127** stays bounded; a cross-link comment points to ADR-040, OPS-65 and #596.

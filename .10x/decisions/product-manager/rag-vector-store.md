# rag-vector-store -- PM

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

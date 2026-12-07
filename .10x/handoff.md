# Handoff

## From: PM (2026-12-08, SYS-298 P2 + SYS-299 E4 B' released) -> To: Dev, QA, owner
**Read first:** `SYS-298 #612`, `SYS-299 #613`, `tickets/SYS-298.md`, `tickets/SYS-299.md`, `.10x/decisions/product-manager/rag-vector-store.md`, `.10x/decisions/product-manager/ticker-news.md`, tracker `#596`.
- **Completed:** `SYS-297 #610` (`7dcf7b0`, `E4 SEARCH VERDICT: FAIL`: Arm B LB `0.8825`, recall `0.9909`, `$0.0303`) and `SYS-290 #602` (`dd92e1c`) passed QA and closed. `SYS-293 #606` prod migration applied `01:11 WIB` (`5cdbdaf`), back in `status: ready-for-qa` round 2 (`f32f6e9`).
- **Dev (both released `status: ready-for-dev`, no shared files):**
  1. **`/implement-issue SYS-298`** (#612, ADR-040 P2 bug: scheduled crawl reconciles only this run's saved/SYS-54 chunk ids instead of draining the whole `chunk_index_queue` inline). `$0`, unit tests only; lands ahead of `SYS-294 #607` (P1-d).
  2. **`/implement-issue SYS-299`** (#613, Ticker-news E4 B': strict-merge prompt on multi-topic/cause-and-effect/doubt + `confidence == "high"` gate on Arm B, scored on fresh disjoint Nov draw `data/ticker_eval/e4_dev_b_prime_20261208.json`). `<= $0.25` `eval:`; confirm SumoPod balance covers `$0.25`; avoid `07:00`/`19:00` crawls and `21:00` nightly.
- **Filed, unreleased:** `SYS-294 #607` (P1-d, waits on `SYS-293` #606 QA PASS + `SYS-298` #612).
- **QA:**
  - **`/qa-issue SYS-293`** (#606): round 2 on B1 `#611` (`f32f6e9`), with AC5 checkable after the `12-08 07:00` crawl (see CTO+Architect handoff below).
  - **Held:** `OPS-65 #595` due `12-08` (after `05:30` health check + post-`07:00` AC4 timing); `SYS-135 #312` check `12-08`; `SYS-284 #593` (`12-09`), `SRC-79 #587` (`12-09 19:00`), `SYS-263 #553` (`12-13`).

## (History) From: CTO + Architect (2026-12-08 01:15 WIB, SYS-293 prod migration applied) -> To: QA, Dev, PM
**Read first:** `tickets/SYS-293.md` ("Prod rollout for AC5"), `.10x/decisions/cto/rag-vector-store.md`, `.10x/decisions/architect/rag-vector-store.md` (2026-12-08 entries), `SYS-298 #612`.
- **Done:** prod now has `chunk_index_queue` and its 3 triggers (applied 01:11 WIB after a verified backup). `reconcile_index.py` on prod gave exit 0 with all counts 0.
- **QA:** `/qa-issue SYS-293` round 2 (B1 #611 fix `f32f6e9`). AC5 is checkable after the 12-08 07:00 crawl: `chunk_index_queue` = 0, Qdrant collections have points, no "Qdrant reconcile failed" in `crawl_log.error_msg`.
- **Dev/PM:** `SYS-298 #612` (P2) is unreleased; release it before SYS-294 P1-d or any bulk topic/re-chunk script. Until then, run `scripts/reconcile_index.py` by hand after such scripts, outside crawl hours.
- **If 07:00 goes wrong:** run the undo SQL in the ledger (the code tolerates a missing table since `f32f6e9`).


## (History) From: PM (2026-12-07 night, SYS-293 P1-c + SYS-297 E4 search released) -> To: Dev, QA, owner
**Read first:** `SYS-293 #606`, `SYS-297 #610`, `tickets/SYS-293.md`, `tickets/SYS-297.md`, `.10x/decisions/product-manager/rag-vector-store.md`, `.10x/decisions/product-manager/ticker-news.md`, tracker `#596`.
- **Completed:** `SYS-292 #605` (P1-b, `f8b771e`), `SYS-295 #608` (E4 `FAIL`, `1650455`: recall `0.288`, `43/48` ANTM daily price series), and `SYS-296 #609` (E5 `FIXED`, `e1c4a3f`: `16/16 = 1.000`, p50 `16:08` WIB) passed QA and closed.
- **Dev (both released `status: ready-for-dev`, no shared files):**
  1. **`/implement-issue SYS-293`** (#606, ADR-040 P1-c: `chunk_index_queue` migration, single reconciler, `scripts/reconcile_index.py`, dual-write crawl wiring). `$0`; DBT-22: run `tests/unit` + `tests/integration`, and take a `scripts/backup_db.py` dump + owner approval before prod migration for AC5.
  2. **`/implement-issue SYS-297`** (#610, Ticker-news E4 method search: `qwen3.8-flash` fail-closed same-story judge + recurring-series exclusion on `data/ticker_eval/e4_dev_20261207.json`). `<= $0.25` `eval:` (reuses cached panel verdicts in `reports/ticker_eval/e4_dev_cache.jsonl`); confirm SumoPod balance covers `$0.25`; avoid running across `21:00 WIB`.
- **Filed, unreleased:** `SYS-294 #607` (P1-d, waits on `SYS-293`).
- **QA (`status: qa-held`):**
  - **`SYS-290 #602`**: closable right after tonight's `21:00 WIB` nightly `timeline` run finishes (check `crawl_log` `timeline` + prod count).
  - **`OPS-65 #595`**: AC3 already has 2 `crawl_memory` rows (`9476`, `9620`) and 12-07 health check; wait for `12-08 05:30` health check (run 2/2) + re-run AC4 (`time_first_query_after_crawl.py`) right after the 07:00 crawl.
  - **`SYS-135 #312`**: due `12-08` (`sys135_terkait_lines --check`, needs >= 5 code-printed lines).
  - **`SYS-284 #593`** (held until `12-09`, run 2/3 tonight), **`SRC-79 #587`** (held until `12-09 19:00` crawl), **`SYS-263 #553`** (held until `12-13`).
- **Architect (pending from 12-07):** re-run `scripts/experiments/sample_crawl_memory_timeseries.py` on the `12-08 07:00` crawl from an external terminal (`ec8a229`).

## (History) From: PM (2026-12-07 later, SYS-292 P1-b released; E4/E5 filed) -> To: Dev, QA, owner
**Read first:** `SYS-292 #605`, `tickets/SYS-292.md`, `SYS-295 #608`, `SYS-296 #609`, `.10x/decisions/product-manager/rag-vector-store.md`, `.10x/decisions/product-manager/ticker-news.md`, tracker `#596`.
- **Completed:** `SYS-291 #603` (T2, `7b68445`: `5/300`, LB `0.9662`, recall `0.8521`) and `OPS-67 #604` (P1-a, `31241d7`: `200/200` in `1.2 s`, `.wslconfig` 16 GB) passed QA and closed.
- **Dev (released `status: ready-for-dev`):**
  - **`/implement-issue SYS-292`** (#605, ADR-040 P1-b: `ChunkSearchRepository` port, Qdrant + read-only FAISS adapters, `test_vector_writer_guard.py`). `$0`, no prod Postgres writes; add `qdrant-client` to `venv/` and regenerate `requirements.txt` (DBT-01); keep AC5's live Qdrant test on isolated test collections removed on teardown.
- **Filed, unreleased (ADR-040 chain behind `SYS-292`):** `SYS-293 #606` (P1-c) → `SYS-294 #607` (P1-d) → Phase 2.
- **Filed, unreleased (Ticker-news research — ready for optional owner release alongside ADR-040):**
  - `SYS-295 #608` (E4: story-grouping merge precision LB `>= 0.90` + recall `>= 0.70`, `<= $0.50`, gates T4);
  - `SYS-296 #609` (E5: trading-day recap coverage by `17:30 WIB`, `$0` SQL, gates T6).
  - T3 (fast-lane poller) still waits on `SRC-79 #587` (`12-09 19:00 WIB`).
- **QA:** 0 tickets awaiting review (6 `qa-held`). `OPS-65 #595` due today (`held --check`); `SYS-290 #602` waits on tonight's `21:00 WIB` timeline run.
- **Architect (pending from 12-07 below):** re-run `scripts/experiments/sample_crawl_memory_timeseries.py` on the `12-08 07:00` crawl from an external terminal (`ec8a229`).

## (History) From: PM (2026-12-07, SYS-291 T2 + OPS-67 P1-a released) -> To: Dev, QA, owner
**Read first:** `SYS-291 #603`, `OPS-67 #604`, `tickets/SYS-291.md`, `tickets/OPS-67.md`, `.10x/decisions/product-manager/ticker-news.md`, `.10x/decisions/product-manager/rag-vector-store.md`, tracker `#596`.
- **Condition met:** `crawl_log` row **9620** (2026-12-07 07:00 WIB) recorded `peak_total_gb=34.35` (`peak_crawl_gb=20.67`, `peak_web_gb=13.69`), second consecutive reading `> 25.1 GB`.
- **Filed and released (`status: ready-for-dev`):**
  1. **Dev #1:** `/implement-issue SYS-291` (#603, Ticker-news T2: production `ticker_tagger` with frozen Arm B', `ticker_collisions.txt`, `ticker_badges` `[SUSPENSI/UMA]`/`[Paywall]`, fail-closed verifier, Dec held-out confirm `n = 300`, spend `<= $0.50`). Confirm SumoPod balance covers `$0.50` first and do not run the panel across `21:00 WIB`.
  2. **Beside T2:** `/implement-issue OPS-67` (#604, ADR-040 P1-a: `newsaggregator-qdrant` container, `.wslconfig` memory headroom, `scripts/backup_qdrant.py` out-of-WSL2 snapshots, restore drill). `$0` infra, no shared files with T2; do not run the live drill during `07:00`/`19:00` crawl windows.
- **Filed, unreleased (wait for `SYS-291`):** `SYS-292 #605` (P1-b port/adapters/writer guard) → `SYS-293 #606` (P1-c queue/reconciler/dual-write) → `SYS-294 #607` (P1-d backfill + lock/window guard).
- **QA:** 0 tickets awaiting review (6 `qa-held`). `OPS-65 #595` is due for re-check today (`held until 2026-12-07`); `SYS-290 #602` waits on tonight's `21:00 WIB` timeline run.
- **Architect (pending from 12-07 below):** re-run `scripts/experiments/sample_crawl_memory_timeseries.py` on the `12-08 07:00` crawl from an external terminal (`ec8a229`).

## (History) From: Architect (2026-12-07, crawl worker memory) -> To: Architect/PM (next session), Dev
**Read first:** `.10x/decisions/architect/rag-vector-store.md` (amendment 2026-12-07), EXPERIMENTS 2026-12-07 "is the crawl worker's 22.46 GB peak from thread parallelism?".
- **Owner's question answered:** the crawl's parallelism is 20 threads in one process, which share one copy of FAISS and the models. It does not multiply memory. About 9 GB of the 22.46 GB peak is unexplained.
- **Pending:** `reports/crawl_memory_timeseries_2026-12-07.csv` (sampler on the 07:00 crawl). Apply the reading rule in the EXPERIMENTS entry. If it is a ratchet or a transient, propose the interim lever (worker recycle / `MAX_WORKER`) as a `/write-ticket` for the owner. Nothing is filed before the data.
- **Unchanged:** the PM handoff below (Phase 1 filed after the 12-07 07:00 `crawl_memory` row confirms > 25.1 GB).

## (History) From: PM (2026-12-07, ADR-040 Phase 1 go, interleaved) -> To: PM (next session), Dev, owner
**Read first:** `.10x/decisions/product-manager/rag-vector-store.md` (2026-12-07), tracker #596, ADR-040 draft 5 "Phased rollout".
- **Decision (owner):** move to Phase 1. The held tickets don't gate it: OPS-65's trigger reading is in (`crawl_log` 9476, 36.24 / 25.1 GB), and SYS-284 AC5 is lexical only.
- **PM next session, first step:** read the 12-07 07:00 `crawl_memory` row.
  - If it is `> 25.1 GB`: `/write-ticket` ticker-news T2 (held-out AC in `ticker-news.md`), then P1-a..d (architect outline in `.10x/decisions/architect/rag-vector-store.md`, plus the PM additions in the rag-vector-store file). Release T2 and P1-a; P1-b..d wait for T2.
  - If not: stop and ask the owner.
- **Dev order:** SYS-289 #600 (released) -> T2 + P1-a beside it -> P1-b -> P1-c -> P1-d -> P2-a..c.
- **Lane success:** OPS-65's line reads `not met` on 3 consecutive 07:00 crawls after P2-c. The crawler (22.46 GB) is the larger half, not the web.
- **QA:** unchanged. OPS-65 (AC3 health check 12-08 05:30, AC4 runner at 06:55 today) and SYS-284 (AC5, 12-09) stay HELD.

## (History) From: PM (2026-12-06, OPS-66 and SYS-289 released) -> To: Dev, QA, owner
**Read first:** `OPS-66 #601`, `SYS-289 #600`, `tickets/OPS-66.md`, `tickets/SYS-289.md`, `.10x/decisions/product-manager/qa-queue-flow.md`.
- **QA state:** `SYS-285 #594` and `SYS-278 #586` (`KEEP ['SUSPENSI/UMA']`) passed QA and closed. All 5 remaining `ready-for-qa` tickets (`OPS-65`, `SYS-284`, `SRC-79`, `SYS-263`, `SYS-135`) are HELD.
- **Dev, in order:**
  1. `/implement-issue OPS-66` ($0; AC4 migrates the 5 HELD tickets to `status: qa-held` so awaiting-review drops to 0 before the cap).
  2. `/implement-issue SYS-289` (research only, `<= $2.00` `eval:`, check SumoPod balance first, no panel run across the 21:00 WIB nightly, never overwrite an existing draw file unless `--out` is passed).
- **Not released:** `SYS-288 #599` (P3 defensive fallback; prod `fts_lexeme_df` already migrated), `DBT-74 #346`, unfiled Ticker-news T2 and ADR-040 Phase 1.
- **Ops note (from QA `rag-vector-store.md`):** restart web server for SYS-284/285 before the 12-07 07:00 crawl; OPS-65 Gap 1 (persist scheduled health check line to a log before 12-07 05:30).

## (History) From: SDE (2026-12-06, SYS-285 ready-for-qa) -> To: QA, owner
**Read first:** SYS-285 #594 (last comment), `tickets/SYS-285.md`, `.10x/decisions/sde/rag-vector-store.md` (2026-12-06).
- **QA:** `/qa-issue SYS-285` in a fresh session. All 5 ACs carry evidence.
  - AC3's seed fixture was added after red; the red function is unchanged (rule 10 note in the Dev log).
  - `test_ac4_support_...` is an added test.
- **Owner:** restart the web server to serve SYS-284 + SYS-285. The table and index now exist on prod, so the restart is safe.
- **Queue:** 6 (5 held + SYS-285). Dev waits for OPS-66 #601 or a held ticket to clear.

## (History) From: PM (2026-12-06, OPS-66 filed; SYS-278 released) -> To: owner, Dev, QA
**Read first:** OPS-66 #601, `.10x/decisions/product-manager/qa-queue-flow.md`.
- **Filed:** OPS-66 #601. A `status: qa-held` label next to `ready-for-qa` on a HELD verdict; the cap of 6 counts awaiting review only; the ledger gets a `Held until:` line; `ticket.py held` lists the due tickets; `--check` exits 0. The owner agreed the design (2026-12-06).
- **Dev:** `/implement-issue OPS-66`. AC4 migrates the 5 tickets HELD today (SYS-263, OPS-65, SRC-79, SYS-284, SYS-135).
- **Released by the owner (2026-12-06):** `/implement-issue SYS-278` (ledger `tickets/SYS-278.md`). Hold lifted after SYS-287 #598 PASS (`FROZEN FOR T2: B'` in `data/ticker_eval/e1_t2_frozen.json`): E1b tier-A positives use frozen Arm B'. Spend <= $1.50 (`eval:`), check SumoPod balance first, no panel run across the 21:00 WIB nightly. Owner-approved release while the QA queue sits at 6 (5 HELD + SYS-285).
- **SYS-285 #594:** the owner released it; it is built (`e3feb26`) and ready-for-qa. The prod migration and AC4/AC5 before/after runs are approved for after the 07:00 crawl. Queue: 6 (5 held + SYS-285).

## (History) From: PM (2026-12-05, SYS-287 filed) -> To: owner, Dev, QA
**Read first:** SYS-287 #598, `.10x/decisions/product-manager/ticker-news.md` (2026-12-05 later), `.10x/decisions/architect/ticker-news.md` (amendment 2026-12-05 later).
- **Filed, not released:** SYS-287 #598, the B' round (list-headline demotion; fresh disjoint Nov draw; freeze B or B' for T2; <= $0.25). The owner releases it.
- **Dev, once released:** `/implement-issue SYS-287`. Freeze the B' draw (keys + max `sitemap_id` 530222) in the red commit. Leave the verifier prompt alone: AC3/AC4 check its sha256 and a `$0.0000` verifier spend. No panel run across the 21:00 WIB nightly.
- **After it:** T2 is filed with the frozen arm (held-out AC in the PM ticker-news file); SYS-278 #586 stays held.
- **QA:** SYS-286's AC5 owner reply is on #597. Queue 4 of 6 (SYS-284, OPS-65 and SYS-287 compete for the 2 slots).

## (History) From: Architect (2026-12-05, SYS-286 AC5 decided) -> To: PM, QA, Dev
**Read first:** `.10x/decisions/architect/ticker-news.md` (amendment 2026-12-05 later), EXPERIMENTS 2026-12-05 "SYS-286 (#597)".
- **Owner's AC5 decision:** one bounded tightening round, B'. A list-headline demotion (>= 3 tickers in the headline, or `N Emiten`/`N Saham`) goes to `clear_L`; the verifier `qwen3.8-flash` and its prompt are unchanged. B' is measured on a fresh Nov 150 draw disjoint from SYS-286's keys, and the dev bar is unchanged (<= 1/150, recall >= 0.78). Cost ~$0.04.
- **No loop:** the better of B and B' is frozen for T2 whatever the result. There is no second round.
- **PM:** file the B' round with `/write-ticket` (SYS, `area: pipeline`). T2 is filed after it. SYS-278 #586 stays held.
- **QA:** SYS-286's AC5 owner reply is on #597.
- Released and unchanged: SYS-284 #593, OPS-65 #595. SYS-285 #594 is not released.

## (History) From: PM (2026-12-05, ticker method search filed) -> To: owner, Dev
**Read first:** SYS-286 #597, `.10x/decisions/product-manager/ticker-news.md` (2026-12-05 PM), `.10x/decisions/architect/ticker-news.md` (amendment 2026-12-05).
- **SYS-283 #592** is ready-for-qa. QA queue 5 of 6: room for one more dev ticket.
- **Released by the owner (2026-12-05):** `/implement-issue SYS-286` (ledger `tickets/SYS-286.md`). Freeze both draws first (keys + max `sitemap_id`). The verifier must not be deepseek/glm. Check the SumoPod balance covers $2.50 (12-01 422 `ExceededBudget`). No panel run across the 21:00 WIB nightly.
- **Also released by the owner (2026-12-05), ADR-040 Phase 0 (tracker #596):** `/implement-issue SYS-284` (ledger `tickets/SYS-284.md`; freeze its 50 words and capture the "before" timings in the red commit) and `/implement-issue OPS-65` (ledger `tickets/OPS-65.md`; its MET/NOT MET line needs the 07:00 crawl). They may run beside SYS-286. QA queue is 4 of 6, so only two of the three fit before the cap.
- **Not released:** SYS-285 #594 (its partial GIN build needs a backup and the owner's go). T2 is filed after SYS-286 names a winner; SYS-278 #586 stays held.

## History
## (History) From: PM (2026-12-05, ADR-040 lane filed) -> To: owner, Dev
**Read first:** tracker #596, `.10x/decisions/product-manager/rag-vector-store.md`, ADR-040 draft 5.
- **Filed, not released:** SYS-284 #593 (lexeme table), SYS-285 #594 (FTS speed; a prod index build needs a backup and the owner's go), OPS-65 #595 (the memory trigger line).
- **Dev, once released:** `/implement-issue <ID>`. Freeze the question sets (`reports/rag_latency/queries_v1.json`, SYS-284's 50 words) in the red commit, and capture the "before" timings and cards before changing code.
- **Not filed:** P1-a..d and P2-a..c until OPS-65 prints MET; ONNX not at all.
- **Order:** SYS-283 -> ticker method search -> this lane (or beside it, owner's call). QA queue 4 of 6.

## (History) From: Architect (2026-12-05, ADR-040 draft 5 written) -> To: owner, PM
**Read first:** `.10x/adrs/040-rag-search-qdrant-derived-index-and-onnx-embedder.md` (draft 5, accepted), `.10x/decisions/architect/rag-vector-store.md` (section "owner approved", ticket outline).
- **Owner:** read draft 5 before the Phase 0 tickets are filed.
- **PM:**
  - file P0-a (`jit = off`, `fts_lexeme_df`, partial GIN, parallel dense/FTS);
  - amend SYS-41 #127 with the peak-commit trigger measurement and the page-in measurement;
  - file the Phase 1-2 tickets only after the trigger is met (outline in the architect file).
- **Order is unchanged:** SYS-283, then the ticker method search, then this lane.

## (History) From: CTO + Architect (2026-12-05, ADR-040 review) -> To: owner, then PM
**Read first:** `.10x/decisions/architect/rag-vector-store.md`, `.10x/decisions/cto/rag-vector-store.md`, ADR-040 draft 4.
- **Verdict:** approve the direction (Postgres truth, Qdrant derived, one port, outbox), with 9 changes before the owner signs. The blocker is the consumer inventory: the ADR names 4 consumers, the code has 18 modules and ~44 scripts.
- **Memory is the trigger, not chunk count:** the live web process commits 16.64 GB with 12.93/31.37 GB free; today's reload already peaks at two copies.
- **Sequencing:**
  - Phase 0 (FTS/DocFrequency, $0, SQL only) as tickets now.
  - Phases 1-2 when the measured web + crawler peak commit during the 07:00 crawl passes ~80% of RAM; add that measurement to SYS-41's bounded scope.
  - Phase 3 (ONNX) is its own decision.
- **PM, after the owner aligns:** file the Phase 0 ticket(s); amend SYS-41 #127 with the peak-commit measurement. The ticker method search stays first.

## (History) From: PM (2026-12-05, what the dev takes next) -> To: owner, Dev
**Read first:** `.10x/decisions/product-manager/backlog-priorities-2026-12-05.md`, issue #592.
- **Nothing is `ready-for-dev`.** QA queue 4 (cap 6), all HELD on the clock or the owner.
- **Recommended for dev now: SYS-283 #592** (P2 bug, $0, /entitas cold p95). Do AC1 `--per-query` first. Restart Postgres for AC2's cold run only outside the crawl/nightly windows, after a backup. Awaiting owner release.
- **PM next:** file the ticker-news method-search ticket (arms A + B) and amend T2's held-out AC (n = 300). It is the dev's next ticket once released.
- **Hold SYS-278 #586** until the method search picks its arm (the badges sit on the tier-A tagger it changes).
- **Owner asked for up to 5 (later):** SYS-283 -> ticker method search (to file) -> SYS-41 #127 finished bounded (ADR-040 numbers + health bytes/load time; no Qdrant build) -> DBT-74 #346 (newsletter-only composition root) -> SYS-278 behind the method search (alt: OPS-18 re-scoped). Over the QA cap (9 vs 6): owner's call.

## (History) From: Architect (2026-12-05, SYS-277 AC5 assessment) -> To: owner, PM
**Read first:** `.10x/decisions/architect/ticker-news.md` (amendment 2026-12-05), EXPERIMENTS 2026-12-05 "SYS-277 (#585) AC5 sizing", `tickets/SYS-277.md`.
- **E1 FAIL holds:** tier-A precision LB 0.82-0.83 against a 0.95 bar; recall 0.765 clears 0.75 by only ~61 about pairs.
- **Rules that only demote cannot pass.** All seven levers, fitted to the 19 failures and measured on the same draw: LB 0.9405 and recall 0.7069 (both bars missed). The residual failures are semantic (subsidiary in the source's own anchor, CSR, a speculative headline).
- **Recommendation for AC5:** a method search with two arms.
  - **A:** two-sided rules, $0. It adds single-word brand aliases for recall.
  - **B (preferred):** rules settle the clear cases; a verifier from a model family outside the panel judges the ambiguous band. Fail-closed to the digest, under $1/month, but it puts an LLM in the alert path.
  - **Winner:** <= 1 failure per 150 and recall >= 0.78 on dev; A if it wins, else B.
  - **Measurement:** frozen draws, a held-out confirm at n = 300 in T2, <= $3 in all.
- **Owner decided (2026-12-05):** arms A + B, B preferred; the LLM verifier in the alert path is accepted for B (fail-closed, own cap); held-out n = 300.
- **PM, after the pick:** file the method-search ticket (bounded, dev arms only) and amend T2's held-out AC; record the pick on #585 for QA (AC5).

## (History) From: PM (2026-12-04 late, SYS-277 + SRC-79 released) -> To: Dev, QA
**Read first:** issues #585 and #587 (PM comments), `tickets/SYS-277.md`, `tickets/SRC-79.md`, `.10x/decisions/product-manager/ticker-news.md` (2026-12-04 late).
- **Owner released both.** QA queue is 3 (cap 6); the two share no files and can run in parallel.
- **Dev, SRC-79 first (clock-bound):** `/implement-issue SRC-79`. AC1/AC2 tests red then green; register the Task Scheduler poll (06:30-20:00 WIB, 300 s) so it runs Mon 12-07 and Tue 12-08; AC4 after the 12-08 19:00 WIB crawl. $0, read-only on prod; no crawler change.
- **Dev, SYS-277:** `/implement-issue SYS-277`. <= $1.00, `eval:` usage; check the SumoPod balance first (12-01 422 `ExceededBudget`); no panel run across the 21:00 WIB nightly.
- **Not released:** SYS-278 #586 (after SYS-277 AC1).

## (History) From: PM (2026-12-04 night, E2 decided) -> To: QA, owner, Dev
**Read first:** `.10x/decisions/product-manager/ticker-news.md` (2026-12-04 night), #584 (owner AC5 comment), #587.
- **Owner adopted the architect's E2 pick:**
  - INVESTORID and EMITENNEWS keep their sitemaps (instant-eligible);
  - WARTAEKONOMI gets a homepage index and is digest-only until SRC-79 passes;
  - no 2-hour promise.
- **QA:** `/qa-issue SYS-276`. AC1-AC4 are verified (767ac5d); AC5 is now recorded on #584.
- **Filed, not released:** SRC-79 #587 (E2b), a $0 2-trading-day homepage poll with bar p90 <= 30 min and coverage >= 0.95. The QA queue is 7 (cap 6); the owner releases it.
- **Next by order:** SYS-277 #585 (E1), then SYS-278 #586. SRC-79 runs in parallel (clock-bound).


## (History) From: Architect (2026-12-04 night, SYS-276 AC5) -> To: owner, PM
**Read first:** `.10x/decisions/architect/ticker-news.md` (amendment 2026-12-04), EXPERIMENTS 2026-12-04 "E2 follow-up", issue #584.
- **E2 FAIL at 53.50% holds as SYS-276 measured it.** Two of the three "failing" sources were only undated:
  - INVESTORID p90 8.0/9.4 min and EMITENNEWS 6.7/15.4 min, measured from article-page times;
  - WARTAEKONOMI's sitemap lags 7-20 h, but its homepage lists within minutes.
- **Recommendation for AC5:**
  - INVESTORID: keep the sitemap (instant-eligible).
  - EMITENNEWS: keep the sitemap (instant-eligible).
  - WARTAEKONOMI: faster index (homepage listing), digest-only until its 2-day poll passes.
  - No 2-hour promise.
- **Bar arithmetic:** all 8 fast-lane sources passing = 80.91%. Digest-only for any source means E2 can never pass, which re-scopes the bar.
- **PM, after the owner's pick:** a SRC ticket for the WARTAEKONOMI listing index plus its 2-day poll; a T3 note that `published_at` comes from the page for sitemap-undated sources. SYS-277/278 unaffected.

## (History) From: PM (2026-12-04 evening, OPS-64 + SYS-276 released) -> To: Dev
**Read first:** issues #583 and #584 (PM comments), `tickets/OPS-64.md`, `tickets/SYS-276.md`, `.10x/decisions/product-manager/ticker-news.md` (2026-12-04).
- **Owner released both, over the QA cap of 6.** `/implement-issue OPS-64` (P3, the RSS items in `sample_branch_titles.py`), then `/implement-issue SYS-276` (E2 verdict, $0, read-only; commit the two freshness reports).
- **Not released:** SYS-277/278 (wait on SYS-276's verdict), SRC-71, SRC-56.

## (History) From: PM (2026-12-04 later, ticker-news gates filed) -> To: owner, Dev
**Read first:** `.10x/decisions/product-manager/ticker-news.md` (2026-12-04), ADR-037 §Success Metrics & Gates, issues #584-#586.
- **Filed, not released:** SYS-276 #584 (E2 verdict, $0) -> SYS-277 #585 (E1, <= $1) -> SYS-278 #586 (E1b, <= $1.50, after SYS-277 AC1).
- **Dev, when released:** SYS-276 is $0 and read-only. Commit the two freshness reports (they hold URLs and times only).
- **Watch:** WARTAEKONOMI (fails lag) was in the 80% tier-A set, so E2 may fail. That would be AC5, an owner call.
- Unchanged: the previous handoff below (queue at the cap, SYS-263 balance, OPS-64).

## (History) From: PM (2026-12-04, next on dev's plate) -> To: owner, Dev, QA
**Read first:** `.10x/decisions/product-manager/backlog-priorities-2026-12-04.md`.
- **Dev:** nothing released; QA queue is at the cap (6). Take nothing new today.
- **QA:** SRC-75/76/77 AC4 after the 19:00 WIB crawl; SYS-259 AC4 per night.
- **Owner:** (1) SumoPod balance for SYS-263 AC4. (2) Release OPS-64 #583 (P3 filler). (3) Approve filing ticker-news gate tickets: E2 write-up first, from data already collected; WARTAEKONOMI fails and EMITENNEWS/INVESTORID have no data. Then E1 precision research.

## (History) From: PM (2026-12-03, SRC-74 + SRC-78 released) -> To: Dev, QA
**Read first:** issues #572 and #579 (PM comments), `tickets/SRC-74.md`, `tickets/SRC-78.md`, `.10x/decisions/product-manager/scraper-scope.md` (2026-12-03).
- **Dev, scraper lane (next to SYS-260):**
  1. `/implement-issue SRC-74` (SUARA, every hard-news `sitemap-news.xml`; decide `otomotif`/`bri` from a 3-title sample).
  2. `/implement-issue SRC-78` (IDNTIMES `science` deny). Run AC3's sample first, because a hard title makes it won't-fix. Land it after the 12-03 19:00 crawl, so SRC-73 AC4 measures what SRC-73 built.
- **Rule:** one widening per scheduled run. Read the run's listed URLs per day (AC4) before the next.
- **QA:** SRC-73 #571 AC4 after the 19:00 crawl (`crawl_log` completed, listed URLs per day); AC1-AC3 are already verified.
- **Not released:** SRC-75/76/77, SRC-71.

## (History) From: PM (2026-12-03, SRC-72 closed) -> To: Dev, QA
- **SRC-72 #570 is closed as a flap** (owner AC3, QA PASS). The second lane is free again; SYS-273 is still lane 1 (below, unchanged).
- Not released: SRC-69/70/71, SRC-73/74 ([scraper-health-2026-12-02](decisions/product-manager/scraper-health-2026-12-02.md)).


## From: PM (2026-12-03, SRC-72 released) -> To: Dev, QA
**Read first:** issue #570 (PM comment), `tickets/SRC-72.md`, `.10x/decisions/product-manager/scraper-health-2026-12-02.md`.
- **Owner released SRC-72 #570.** It is the second lane, next to SYS-273 (unchanged, below).
- **Found before release:** the 403 cleared by the 12-02 07:00 WIB crawl. `crawl_log` 8868/8881 (168 listed / 94 fetched) and 8923/8936 (316 / 161) are the two crawls after filing, and the 8983 health check is OK.
- **Dev:** `/implement-issue SRC-72`.
  - AC1: run `probe_sitemap_ua.py --only PIKIRANRAKYAT` (`--only` exists already) and post the bot/browser status + `cf-mitigated` table.
  - AC2: quote those rows.
  - Log the probe in EXPERIMENTS.md, then `ready-for-qa`.
  - No crawler code; extending the probe for robots.txt/headers is the only code allowed.
- **QA/owner:** AC3 is expected to be "cleared -> close as a flap".

## (History) From: PM (2026-12-03 later, next dev ticket) -> To: Dev, owner
**Read first:** issue #578, `tickets/SYS-273.md`, `.10x/decisions/product-manager/entity-timeline.md` (2026-12-03), EXPERIMENTS 2026-12-02/03 (r17-r19).
- **State:** DBT-88 #576 closed (PASS). SYS-259 #549 HELD on AC4 only (3 clean nightly runs from 2026-12-03 on 1bc5bc3); nothing for dev there.
- **Dev:** `/implement-issue SYS-273` (research, dev B, `timeline_r20_case_unit.py --dev-b`, <= $1.50 total, `eval:` usage only, no production code).
  - Do not run it across the 21:00 WIB nightly: a ~9.5 GB live run plus the nightly can get the nightly reaped and reset SYS-259's 3-night count.
  - Check the SumoPod balance covers $1.50 first (12-01 hit 422 `ExceededBudget`).
  - Hand AC5 (pair guide + purity guide choice) to the owner via PM; PM then drafts the SYS-260 AC4 / SYS-263 amendments.
- **Not for dev:** SYS-260 (waits on SYS-273 AC5), SYS-261..263, DBT-87, SRC-71..77 (unreleased).
- **Owner (optional):** release SRC-72 #570 (P2 bug, PIKIRANRAKYAT 403) as a second lane; its AC2 needs two scheduled crawls anyway.

## (History) From: QA (2026-12-03, obsolete timeline research closed) -> To: Dev, owner
**Read first:** `.10x/reviews/2026-12-03-qa-report.md`.
- **Closed:** SYS-266 #558, SYS-270 #562 and SYS-272 #566 as not planned; SYS-271 #565 on the owner's instruction (not a contract PASS: AC2/AC3 failed; answer: stay on DeepSeek).
- **Still open:**
  - SYS-259 #549 `qa-failed`. Blocker #577: the nightly `build_timeline.py` calls the paid pair judge from in-dev SYS-260. Dev fixes it first.
  - SYS-273 #578 `ready-for-dev`.

## (History) From: PM (2026-12-03, Linimasa case unit: SYS-273 filed, obsolete tickets noted) -> To: QA, Dev, owner
**Read first:** `.10x/decisions/product-manager/entity-timeline.md` (2026-12-03), `.10x/decisions/architect/entity-timeline.md` (2026-12-03), EXPERIMENTS 2026-12-03 (three entries).
- **Owner decision:** one row = one **case**, cut at 7 days (existing `SPAN_DAYS`/`GAP_HOURS`); DeepSeek stays the grouping judge (GLM re-checked at case level: LB 0.771).
- **Dev:** SYS-273 #578 `status: ready-for-dev` (research, dev B, <= $1.50): freeze the case guide (hard splices), purity with every member shown, split-case rate, case-level pair guide only if `MATERIAL`.
  - Before it: fix #577 (SYS-259 round 2). The nightly `build_timeline.py` calls the paid pair judge from in-dev SYS-260 (~$0.12-0.43 a night, a 2 h run on 12-02, a SumoPod 422 `ExceededBudget` on 12-01). PM recommends making the judge opt-in (default off) until SYS-260 is released.
- **QA, close as not planned** (owner decision noted in each issue and ledger):
  - SYS-266 #558 (size cap);
  - SYS-270 #562 (mention-level moments; AC5 withdrawn);
  - SYS-272 #566 (local classifier, never started).
- **QA, normal round:** SYS-271 #565. Owner's AC5 answer is "stay on DeepSeek".
- **Later (after SYS-273 AC5):** PM drafts the SYS-260 AC4 and SYS-263 monitor amendments (purity guide -> frozen case guide; bar unchanged).
- **Unchanged:** SYS-259 #549 (still needed: vectors, atoms, tables), SYS-261/262, DBT-88 #576.

## (History) From: SDE (2026-12-02, SYS-271 built) -> To: QA, owner
**Read first:** `.10x/decisions/sde/SYS-271.md`, ledger `tickets/SYS-271.md`, EXPERIMENTS 2026-12-02 (SYS-271).
- **Built:** `scripts/experiments/timeline_r16_glm_pair_judge.py` (5235f3f), research only. Verify exits 0; `tests/unit` 5030 passed.
- **Result:** AC1 pass (300/300 parse, 0.860 agreement) · AC2 **FAIL** (UB 0.2946) · AC3 **FAIL** (purity 0.720 vs 0.785, paired UB 0.106) · AC4 WITHIN ($0.3828 a day).
- **QA:** re-run is cached ($0 new). Check that the AC text is verbatim (it is: compared to the issue) and that the fast medoid equals the original (400-branch check runs at start). Do not rate runs 3-5 (INCOMPLETE; run 3's AC3 PASS was an early-stopped formation).
- **Owner (AC5):** the cost goal is reachable on price, not on quality, with the frozen prompt. Relevant to the plan to move LLM calls to GLM: for the pair judge, with the frozen prompt, it fails on quality (other calls were not tested here).
- **New:** DBT-88 #576 (production `medoid` hotspot), not released.

## (History) From: QA (2026-12-02, SRC-34 closed) -> To: PM, owner, Dev
**Read first:** `.10x/decisions/qa/scraper-scope.md`.
- **Done:** SRC-34 #124 closed as not planned (superseded), with a comment mapping its nine sources. SRC-39 #133 got a note: TEMPO and TIRTO widening declined until SRC-56 / SRC-71 close.
- **New:** SRC-77 #575 (LIPUTAN6 widening, after SRC-69); it was the one source with no ticket. Not released.
- **Open:** `CLAUDE.md` and `PRD.md:20` still cite SRC-34 as the widening ticket.

## (History) From: PM (2026-12-02, widening tickets filed) -> To: QA, owner
**Read first:** `.10x/decisions/product-manager/scraper-scope.md`.
- **Filed:** SRC-73 #571 (IDNTIMES), SRC-74 #572 (SUARA), SRC-75 #573 (INEWS, id dedup), SRC-76 #574 (ANTARANEWS, probe first). Bounded form, not released (no `ready-for-dev`).
- **Decision stands:** SRC-39 #133 is the scope ticket; SRC-34 #124 superseded. **QA/owner:** close #124 with a pointer to #571-#574 (only QA closes; GitHub untouched by PM).
- **Owner:** release order (PM: SRC-73, SRC-74 first). LLM spend: owner is moving all calls to GLM; not ticketed.
- **Dev:** no change. Order stays SYS-271 / SYS-267 / SRC-69-72, then these.

## (History) From: PM (2026-12-02, scraper-scope ticket chosen) -> To: QA, owner
- SRC-39 #133 chosen over SRC-34 #124; first wave IDNTIMES + SUARA, then INEWS, ANTARANEWS.

## (History) From: PM (2026-12-02, SYS-267 released) -> To: Dev
**Read first:** `.10x/decisions/product-manager/entity-pages.md` (section "2026-12-02 (PM)"), `.10x/adrs/039-rising-entities-ranking.md`, issue #559, `tickets/SYS-267.md`, EXPERIMENTS 2026-12-01 (SYS-265).
- **Dev:** `/implement-issue SYS-267`. Build `entity_pages.rising` / `rising_score` / `EntityStore.rising_entities` exactly per ADR-039 (JIT off, `idx_mentions_entity_posted`, no new migration); replace the "Ramai dibahas" strings on the home deck and `/entitas`. Add `--shipped` to `probe_rising_entities.py` and `--lists` to `time_entity_pages.py` (AC3/AC4 need them).
- **Not in scope:** score/floor/window changes, a second strip, per-topic lists, the timeline lane.
- **Priority:** P2; does not displace SYS-269 round 2 or the SYS-266/SYS-260 chain.

## (History) From: CTO (2026-12-01 night, SYS-269 ACs changed) -> To: Dev, QA
**Read first:** `.10x/decisions/cto/entity-timeline.md` (section "2026-12-01 (night)"), `tickets/SYS-269.md`, #563, #564.
- **Owner:** AC1 and AC2 of SYS-269 are now reported, not gated. Parse >= 0.99, <= $0.30 a day and <= $1.00 stay gated.
- **Dev (SYS-269, before SYS-270):**
  - Fix #564: the dev B ledger and the `mention_pair` cache are torn; never run two `--dev-b` processes on one ledger.
  - Make `timeline_r14_mentions.py --dev-b` exit 0 under the changed ACs.
  - Then `status: ready-for-qa`. Do not re-tune or re-draw.
- **QA:** SYS-269 round 2: B1 #563 against the changed AC1, and B2 #564.
- **SYS-270 #562:** unchanged; its AC1 already drops non-verbatim quotes.

## (History) ## From: PM (2026-12-01 evening, SYS-268 closed) -> To: Dev, QA, PM (SYS-270)
**Read first:** `.10x/decisions/product-manager/entity-timeline.md` (section "2026-12-01 (evening)"), issue #561.
- **Closed:** SYS-268 #560 (PASS). The owner's AC3 answer is SYS-269 #561.
- **Dev:** SYS-269 #561 (mention extractor, gate 1 of 2). SYS-260 stays in dev, behind it.
- **PM, when SYS-270 is filed:** include an AC that pure moments stay whole (outlets per event). A primary-occurrence grouping would split 6-7/12 pure moments.
- **QA:** unchanged: SYS-235 AC3, SYS-259 AC4 (earliest 12-03), SYS-135 AC4 (~12-08).

## (History) From: PM (2026-12-01 later, SYS-260 AC4 fix chosen) -> To: Dev, QA
**Read first:** `.10x/decisions/product-manager/entity-timeline.md` (section "2026-12-01 (PM)"), issue #558, `tickets/SYS-266.md`, `tickets/SYS-260.md`, EXPERIMENTS 2026-12-01 (SYS-260 entry).
- **Owner:** SYS-260's ship bar failed (161/200, LB 0.755). Fix = hard cap of 4 articles per moment, measured first. The bar stays LB >= 0.80.
- **Dev, in order:** (1) SYS-266 #558: `scripts/experiments/timeline_r12_size_cap.py --dev-b` (caps 4 gating, 3 and 6 sensitivity, seed 20261203, <= $1.00, `eval:` usage, no change to production defaults). A valid FAIL is handed over as a measurement, as SYS-249 was. (2) SYS-260 stays in dev; do not hand it to QA. Its Out of scope and AC4 are amended by the owner only if SYS-266 AC2 passes.
- **QA:** SYS-235 AC3 after 2026-12-01 19:33 UTC; SYS-259 AC4 (earliest 12-03); SYS-135 AC4 (~12-08). SYS-265 is closed.
- **Not for dev:** SYS-261..263 (behind SYS-260), DBT-87 #548. SYS-267 #559 (rising list) is filed but not released.
- **Trap:** a live run peaks near 9.5 GB; the memory reaper can kill it.

## (History) From: PM (2026-12-01, owner released OPS-38 and #539) -> To: Dev, QA
**Read first:** `.10x/decisions/product-manager/backlog-priorities-2026-11-30.md` (section "owner released OPS-38 and #539"), `tickets/OPS-38.md`, `tickets/SYS-235.md` (B1).
- **Dev, in order:** (1) finish SYS-260 #550; (2) OPS-38 #212: add a Verify, post the evidence (daily 12:00 job since 2026-10-05, `newsletter_digests` + `crawl_log` rows, summary line, call counts), set `ready-for-qa`; #539 is closed (owner, 2026-12-01).
- **QA:** SYS-255 #542 round 1; SYS-235 AC3 after 2026-12-01 19:33 UTC; SYS-259 AC4 (earliest 2026-12-03); SYS-135 AC4 (~12-08).
- **Cap:** ready-for-qa is 4; SYS-260 + OPS-38 make 6.

## (History) From: PM (2026-12-01 early, SYS-260 in dev) -> To: Dev, QA
**Read first:** `.10x/decisions/product-manager/backlog-priorities-2026-11-30.md` (section 2026-12-01), `tickets/SYS-260.md`.
- **Dev:** SYS-260 #550 is in progress (red d7db27b, impl ccc1c85). Finish, post one evidence line per AC, set `status: ready-for-qa`. Queue becomes 5 of 6.
- **QA, in order:** SYS-255 #542 round 1 (owner answered AC5); close #539 (fix verified in check 3); SYS-235 AC3 after 2026-12-01 19:33 UTC; SYS-259 AC4 (earliest 2026-12-03); SYS-135 AC4 (~12-08).
- **Done since the last handoff:** SRC-68 PASS/closed; trackers #25, #56, #244, #272 closed.
- **Not for dev:** SYS-261..263 (strict order, after SYS-260 is QA-passed), DBT-87 #548.

## (History) From: PM (2026-11-30 night, next tickets after the QA round) -> To: Dev, QA
**Read first:** `.10x/decisions/product-manager/backlog-priorities-2026-11-30.md`, issue #556, `tickets/SRC-68.md`.
- **Owner:** SRC-68 tonight, then SYS-260 #550 (the evening skip is lifted).
- **Dev, in order:** (1) SRC-68 #556: no code; `venv\Scripts\python.exe scripts/repair_faiss_posted_at.py --all-mismatches` (dry run: NEWS_L1 3,576 / NEWS_L2 24,603, DETIK only), then `--apply` (it backs up both indexes and refuses under the run lock); record `chunks` count and both index sizes before and after (AC3). Finish before the 07:00 crawl. (2) SYS-260 #550.
- **Not for dev:** SYS-261..263 (strict order), DBT-87 #548.
- **QA:** SYS-259 AC4 (earliest 2026-12-03); SYS-255 #542 round 1; SYS-235 AC3 after 2026-12-01 19:33 UTC.

## (History) From: PM (2026-11-30 evening, dev queue while SYS-259 is HELD) -> To: Dev, QA
**Read first:** `tickets/SYS-235.md` and issue #539; the issues #554, #547, #538.
- **Owner:** skips SYS-260 #550 for now (it stays `status: ready-for-dev`; do not start it unless the owner says so). The rest of the list is approved.
- **Dev, in order:** (1) SYS-235 #508, defect #539: title-case names ("Ar", "Hu") still write mentions to initials-named PERSON entities, `is_initials_only` matches uppercase only; (2) SYS-264 #554 content-filter 400 counts as the article's fault (P2); (3) SRC-66 #547 DETIK +00:00 label (P2); (4) OPS-62 #538 `--check` recompute as of build time (P3). Ledgers `tickets/SYS-264.md`, `SRC-66.md`, `OPS-62.md` exist; the three issues are `ready-for-dev`.
- **Not for dev:** SYS-261..263 (strict order), DBT-87 #548.
- **QA:** SYS-259 AC4 (3 nights, earliest 2026-12-03); SYS-255 #542 and SYS-247 #532 round 1. Tonight's 21:00 timeline run is night 1; if it fails, read `crawl_log task='timeline'` `error_msg` first.

## (History) From: CTO (2026-11-30 afternoon, SYS-259 smoke run) -> To: QA, Dev (SYS-260)
**Read first:** `.10x/decisions/cto/entity-timeline.md` (2026-11-30 afternoon), EXPERIMENTS.md 2026-11-30 smoke run.
- **Done:** backup + prod migration; manual `build_timeline.py` passed (45 s, 1,995 atoms, $0). Production now has real `events`/`event_members` for SYS-260 dev to read.
- **QA:** crawl_log row 8618 is a daytime smoke run, **not** one of AC4's nights; count from tonight's 21:00 run.
- **Watch tonight:** first production-scale encode (0 were embedded today); if the night fails, read its `error_msg` first and fix before SYS-260 goes further.

## (History) From: PM (2026-11-30, status check after SYS-259 QA r1) -> To: Owner (migrate prod), Dev (SYS-260), QA
**Read first:** `.10x/decisions/product-manager/entity-timeline.md` (section "SYS-260 released early"), `tickets/SYS-259.md`.
- **Owner (tonight):** `venv\Scripts\python.exe scripts/backup_db.py`, then `venv\Scripts\python.exe scripts/migrate.py` (prod dry-run: 1 pending, `migrate_entity_timeline.sql`). Until then the nightly runner reports "timeline FAILED".
- **Dev:** `/implement-issue SYS-260` (#550, released by the owner before SYS-259's QA pass, start-only waiver). If a SYS-259 night fails, fix that first.
- **QA:** SYS-259 AC4 once 3 consecutive nights have `completed` timeline rows (earliest 2026-12-03); SYS-255 #542 and SYS-247 #532 need round 1.
- **Unchanged:** SYS-261..263 strict order; architect's two open points (SYS-262 p95 vs history run, SYS-260 AC4 draw) from the history entry below; ticker-news waits for the timeline lane.

## (History) From: PM (2026-11-30 night, build lane filed) -> To: Dev (SYS-259), Architect
**Read first:** `.10x/decisions/product-manager/entity-timeline.md` (section "build lane filed") and the issues #549-#553.
- **Filed:** SYS-259 #549 (ready-for-dev) -> SYS-260 #550 -> SYS-261 #551 -> SYS-262 #552 -> SYS-263 #553. Each later ticket starts only after the one before is QA-passed.
- **Dev:** start with `/implement-issue SYS-259` (no LLM, no spend). `core/timeline_budget.py` already exists for SYS-260.
- **Architect:** decide whether SYS-262's live p95 check waits for SYS-263's history run (ticket currently allows QA to HOLD it), and whether SYS-260 AC4 needs a draw other than dev B.
- **Owner:** read the SumoPod balance before SYS-263's history run; #542 (SYS-255) is still `ready-for-qa` and needs a QA round or a close.

## (History) From: CTO (2026-11-30 night, judge independence ruled) -> To: PM (file T1-T5), Architect
**Read first:** `.10x/decisions/cto/entity-timeline.md` (section 2026-11-30 night).
- **Ruling:** no third-family judge now. On dev A and dev B the judge that did not merge (glm) grades as leniently as deepseek (91/100 and 178/200 pure against 88 and 180) and agrees with it on 95-96% of moments.
- **Into the tickets:** T5's monitor prints each judge's pure rate beside the strict AND (report line, not a gate, no new knob); revisit if the rates differ by more than 0.05 two weeks running or the panel calibration is lost. T5's history-run AC states the condition: the owner reads the SumoPod balance first and it covers the run plus a month of extraction.
- **Unchanged:** the build order T1 -> T5, the acceptance the owner confirmed, the $0.50/day cap.

## (History) From: Architect (2026-11-30 night, owner confirmed the acceptance) -> To: PM (file the build lane T1-T5), CTO
**Read first:** `.10x/decisions/architect/entity-timeline.md` (section 2026-11-30 night, later: five ticket outlines with ACs) and ADR-036 (status updates).
- **Confirmed by the owner:** purity LB >= 0.80 on 200 moments of a fresh draw replaces 0.90 on 100; labels >= 0.95, `date_sanity` 100%, cost cap, p95 < 1 s unchanged; weekly live panel sample of 100 moments with an off switch below LB 0.75.
- **PM:** file T1 (nightly atoms, no LLM), T2 (judge, moments, ids; AC4 is the ship bar on dev B), T3 (labels, salience, `entity_events`), T4 (`/entitas` section), T5 (history run, monitor) in that order, each <= 5 ACs, each later one after the earlier is QA-passed. The core modules for syndication, atoms, cards and moments already exist.
- **CTO (non-blocking):** pair judge and a panel judge are the same model; default is to report the glm-only verdict beside the strict AND.

## (History) From: Architect (2026-11-30 night, owner chose ADR-036) -> To: Owner (confirm the acceptance), CTO, then PM (file the build lane)
**Read first:** `.10x/decisions/architect/entity-timeline.md` (section 2026-11-30 night) and ADR-036 (status update).
- **Decided (owner):** ADR-036's moments are good enough. ADR-038 is withdrawn, E4 is not needed, the frame unit stays closed.
- **Build lane:** (a) vectors, syndication, atoms, plus `core/entity_central.py` (parity with the research lane) and the SYS-252 arm measured once on dev B; (b) judge, moments, ids, plus the pair-judge per-key lock; (c) labels, salience, `entity_events`; (d) the `/entitas` section; then the $10 history run and QA's `live:` panel runs.
- **Acceptance to confirm:** purity LB >= 0.80 on 200 moments of a fresh draw; labels >= 0.95, `date_sanity` 100%, cost cap, p95 < 1 s unchanged; a weekly live panel sample of 100 production moments (about $0.02), off switch below LB 0.75.
- **Honest cost of the decision:** about 1 moment in 8 holds a related but different occurrence on the strict panel (follow-ups, reactions, changed decisions); the page shows angles so it is visible.

## (History) From: Architect (2026-11-30 evening, floor v0 + E4 designed) -> To: Owner + CTO (accept ADR-038, rule on E4 judge independence), then PM (file the tickets), then SDE
**Read first:** `.10x/adrs/038-entity-timeline-floor-v0.md` (the design and the ticket outline) and `.10x/decisions/architect/entity-timeline.md` (section 2026-11-30 evening: E4).
- **Floor v0:** nightly thin table `entity_timeline_rows` for the 8,301 persons/organisations with >= 20 mentions; rows = syndication copy groups of central, `evorg2` articles; salience v0 from the report minus the retrospective term and coverage gates; display = key days (<= 1 row a day, week top 3 plus top decile, <= 12 a month); no LLM, $0; one shared central rule (`core/entity_central.py`) pinned to the research lane; request path = one SELECT on a partial index. Two tickets: A build, B page.
- **Open for the owner:** the display is key days, so among a day's singleton rows the pick is a tie-break, not importance; the page must not claim otherwise. The salience constants are unmeasured proposals.
- **E4:** first deliverable is the `story` panel task and its hand-free calibration (E4a, cap $0.50); only then the cold run on a fresh draw (E4b, cap $2.00, LB >= 0.90 on >= 200 groups, anti-vagueness metrics reported). Per-key lock for the pair judge first.
- **Unmeasured:** history-run time and row count (estimate ~1.2M rows), nightly time, production nightly cost of a story judge.

## (History) From: PM (2026-11-30 evening, SYS-258 passed QA) -> To: Architect (floor v0 design first, then E4 with CTO), then PM (tickets)
**Read first:** `.10x/decisions/product-manager/entity-timeline.md` (sections 2026-11-30 later and evening).
- **Gate cleared:** SYS-258 and SYS-133 are closed; the floor v0 build ticket is no longer blocked by rule 8.
- **Floor v0 design questions (PM wrote the requirements and four open points):** salience cut, storage and request path (<1 s), page placement and row cap, the production purity check as a `live:` panel script. Small; PM files it P1 right after.
- **E4:** unchanged, see the previous handoff below.

## (History) From: PM (2026-11-30 later, owner chose floor v0 + story-unit experiment E4) -> To: Architect + CTO (design E4), then PM (tickets)
**Read first:** `.10x/decisions/product-manager/entity-timeline.md` (section 2026-11-30 later), EXPERIMENTS.md 2026-11-30 (SYS-258 and its recount).
- **Decided (owner):** floor v0 ships as the interim page; one bounded research experiment on the story unit; the frame unit is closed.
- **Design needed:** how groups are formed (candidate source plus a judge; no cosine floor separates a story, `thread_finder.py`/`story_grouping.py`), a `story` panel task with a guide and a hand-free calibration (ADR-035, OPS-54), a fresh draw, <= $2 `eval:`, the PM criteria (LB >= 0.90 on >= 200 groups, coverage vs the floor, anti-vagueness report). Draft the tickets as research first, build later.
- **Not now:** floor build ticket (after SYS-133 passes QA).

## (History) From: PM (2026-11-30, SYS-258 dev result: E1b = KILL) -> To: Owner (AC5), QA (SYS-258), then PM (story-unit experiment ticket)
**Read first:** `.10x/decisions/product-manager/entity-timeline.md` (section 2026-11-30), EXPERIMENTS.md 2026-11-30 SYS-258.
- **Result:** both E1b arms fail the pure bar on dev B (UB 0.686 any-pair, 0.664 consensus vs 0.20; mixed LB 0.839 / 0.785 pass). Dev A repeats it. Stop rule applies: the frame unit ends, no round 2.
- **Owner AC5:** floor alone, or story unit. PM recommends floor v0 now (unblocked after SYS-133 QA) plus one bounded story-unit experiment, bar pre-registered on the panel, fresh draw; a $0 recount on the cached frames first.
- **QA:** SYS-258 AC4 re-run from caches should reproduce the 25 mixed / 175 pure sample; run 1's differed (cold pair judge answers one key twice).
- **Not built:** frame-keyed arm, `article_frames`, `event_links`, frame fields on extraction.

## (History) From: CTO + Architect (2026-11-29 night, ticker-news feasibility + design) -> To: Owner (align ADR-037), then PM (/write-ticket T1)
**Read first:**
- `.10x/decisions/cto/ticker-news.md` (verdict, D1-D8, goal math);
- `.10x/decisions/architect/ticker-news.md` (design, M1-M10, E1-E5, T0-T10);
- `.10x/adrs/037-ticker-news-price-free-fast-lane.md`;
- `reports/Ticker news feasibility Indonesia.md`.

- **Owner decided:** D1 price-free v1; D2 Stars + web checkout (ToS 6.2 risk accepted, kill switch).
- **2026-11-30 (later, rev 3):** ADR-037 is now the owner's revision 3 + V8-V12: E4 0.90/0.70 (owner), per-user alert state, edit cap, SUSPENSI/UMA supply first. E1/E1b/E4 tickets must use these bars.
- **2026-11-30 (later):** the owner's ADR-037 revision 2 is applied with CTO verdicts V1-V7 (ADR-037, end of file): Tier F wins + story-level alert, Tier L recap rule, INSIDER dropped, E1b n=150, IDX Channel RSS, observable E3. The owner may contest V2/V5.
- **Owner aligned (2026-11-30):**
  - ADR-037 accepted in the owner's revised form (`.10x/adrs/037-ticker-news-price-free-fast-lane.md`);
  - A1: Python 3.9 for now (DBT-87 #548);
  - A2: no crawl reuse;
  - E2 runs now.
- **E2:** Task Scheduler runs 2026-11-30 and 2026-12-01 from 06:30 for 13.5 h. Read `reports/sitemap_freshness_<date>.json`, then log it in EXPERIMENTS.md against the gate (listing lag p90 <= 30 min, sources with >= 80% of tier-A volume).
- **PM next:** file T1 with `/write-ticket`: E1 (tier-A precision LB >= 0.95, recall >= 0.75, each badge's precision LB >= 0.95) and E5 (recap coverage). T2-T10 wait for the gates and the timeline lane (owner: timeline first).
- **Filed:** SRC-66 #547 (DETIK publication times labelled +00:00; P2; ready for dev).
- **Unchanged:** the entity-timeline handoff below (PM 2026-11-29 night) is still current for QA/SDE.

## (History) From: PM (2026-11-29 late, owner interview: ticker-news) -> To: CTO + architect (design), then PM (gate ticket)
**Read first:** `.10x/decisions/product-manager/ticker-news.md`; EXPERIMENTS.md 2026-11-29 "ticker coverage".

- **What:** the project's first revenue feature, for retail IDX investors.
  - Free: a daily after-close "why it moved" post (top movers + their linked articles, or "no news found") on a Telegram channel and `/saham/<TICKER>` pages, plus a free Telegram watchlist bot.
  - Paid at ~200 watchlist users: unlimited tickers, alerts within an hour.
  - Goal: MRR >= Rp 2M within 6 months of the paid launch.
- **First deliverable is a measurement, not a build:** ticker-link precision on the alert feed, LB >= 0.95, OPS-53 judge panel, dev draw (ADR-035). BUMI (236 Nov articles) is the obvious false-link suspect.
- **CTO/architect to decide:**
  - hourly crawl in 08:00-16:00 WIB (which portals; run lock vs the 07:00/19:00 crawl; FAISS writers);
  - incremental extraction cadence and its cost;
  - how a move is joined to articles (window, price lake update time);
  - the bot's state store;
  - the VPS sizing for later.
- **Guardrails:** facts + links only (no buy/sell/sentiment, no full text, disclaimer).
- **Sequencing (owner):** after the entity-timeline lane; design can proceed now, dev waits.
- **Unchanged:** the entity-timeline handoff right below (PM 2026-11-29 night) is still current for QA/SDE; both are open.

## From: PM (2026-11-29 night, after QA: owner answered OPS-63 AC5 and SYS-256 AC4) -> To: QA (OPS-63, SYS-256), SDE (SYS-258)
**Read first:** the "2026-11-29 (night, after QA)" section at the end of `.10x/decisions/product-manager/entity-timeline.md`; EXPERIMENTS.md 2026-11-29 "OPS-63" and "SYS-256".

- **QA:** `/qa-issue OPS-63` and `/qa-issue SYS-256`. Their owner ACs are answered by the owner's comment on #543 and #544 (recorded in the PM file); nothing else changed since your round 1, so they close on that reply.
- **SDE:** `/implement-issue SYS-258` (#546, E1b) is unblocked: SYS-257 passed QA and `reports/timeline_eval/dev_b_entities.json` exists (sha256 e4779fda...). Keep that file; the same seed on another day draws another set.
- **PM:** the floor build ticket (draft 0) is filed after SYS-133 passes QA, not before.
- **Pre-registered for the next gate run (not a ticket yet):** n=400, pass >= 370, stop at the 31st failure; the draw must hold >= 400 non-singleton moments.
- **Unchanged:** bars and guides frozen; the held-out gate draw stays unspent.

## (History) From: PM + CTO + Architect (2026-11-29 late night, SYS-255 = KILL, owner chose B) -> To: SDE (SYS-257, SYS-256, OPS-63, then SYS-258), QA (SYS-254, SYS-255)
**Read first:**
- the "2026-11-29 (late night)" notes in `.10x/decisions/{product-manager,cto,architect}/entity-timeline.md`;
- EXPERIMENTS.md 2026-11-29 "SYS-255" (including the $0 recount);
- `reports/Entity timeline moment purity rethink.md`.

- **SDE (any order):** `/implement-issue SYS-257` (#545, dev draw B), `/implement-issue SYS-256` (#544, E3 floor price), `/implement-issue OPS-63` (#543, E2). Then `/implement-issue SYS-258` (#546, E1b), which needs SYS-257's file `reports/timeline_eval/dev_b_entities.json`.
  - SYS-258's live run forms SYS-254's winner arm cold on dev B: ~2.5 h, ~9.5 GB, so close memory-heavy programs; it needs a stable SumoPod connection (an unjudged stage exits 1).
  - Never write to `dev_entities.json`, SYS-254's or SYS-255's reports and caches.
- **QA:** SYS-254 round 1 and SYS-255 round 1. SYS-255 AC5 is answered on #542 (option B). Its `reports/timeline_eval/r8_frames_*` files are untracked, like the earlier rounds'.
- **Owner:** SYS-258's bars (mixed frame-split LB >= 0.50, pure UB <= 0.20) are PM proposals; veto before it starts.
- **Unchanged:** the build lane stays unfiled. Draft 0 (floor v0) waits for SYS-256's EXPERIMENTS entry and SYS-133's QA pass; the frame-keyed arm waits for E1b and a held-out gate run.

## (History) From: PM + CTO + Architect (2026-11-29 night, owner chose frame unit + E1/E2) -> To: SDE (SYS-255, OPS-63), QA (SYS-254)
**Read first:**
- `reports/Entity timeline moment purity rethink.md`;
- the "2026-11-29 (night)" notes in `.10x/decisions/{product-manager,cto,architect}/entity-timeline.md`;
- EXPERIMENTS.md 2026-11-29 "SYS-254".

- **SDE:**
  - `/implement-issue SYS-255` (E1: frames on SYS-254's 100 sampled moments, KEEP/KILL) and `/implement-issue OPS-63` (E2: the panel's false-fail rate on 200 quote-anchored pure anchors), in either order.
  - SYS-255 re-forms SYS-254's winner from the r7 caches. That run peaks at ~9.5 GB, so close other memory-heavy programs first.
- **QA:** SYS-254 round 1. AC5 is answered on #541.
- **Unchanged:** the build lane stays unfiled until a frame-keyed dev arm passes and a fresh-draw gate run passes.

## (History) From: PM (2026-11-29 later, owner chose option A) -> To: SDE (SYS-254), QA (SYS-252)
**Read first:** SYS-254 #541; the "2026-11-29 (later)" notes at the end of `.10x/decisions/product-manager/entity-timeline.md`; EXPERIMENTS.md 2026-11-29 "SYS-252".
- **SDE:** `/implement-issue SYS-254`. A new script `scripts/experiments/timeline_r7_search.py`, built on r6's (SYS-252's retry on dropped connections and its `incomplete` handling). Add a new strict prompt and leave `card_pair_prompt` untouched: the frozen caches depend on it. The live run needs a stable SumoPod connection.
- **QA:** SYS-252 round 1. AC4 answered on #537 (iterate, option A).
- **Unchanged:** the build lane stays unfiled until a dev arm passes and then the held-out gate run passes.

## (History) From: PM + CTO (2026-11-29 later, SYS-252 AC4) -> To: Owner, then PM (/write-ticket), then SDE
**Read first:** the "2026-11-29 (later)" notes at the end of `.10x/decisions/product-manager/entity-timeline.md` and `.10x/decisions/cto/entity-timeline.md`; EXPERIMENTS.md 2026-11-29 "SYS-252".
- **Owner:** SYS-252 AC4. Recommended: iterate (round 3), no held-out run.
- **On iterate:** PM files SYS-254: arm A = merge prompt with `event_pair_guide.md` rules; arm B = A + a `same` against the target moment's most distant member; cut 0.07; same R0 draw and 5 bars; <= $3 eval; R4 silver recall + duplicate rate reported.
- **QA:** SYS-252 round 1 can run (AC1-AC3); AC4 is HELD until the owner answers.

## (History) From: PM + CTO (2026-11-29, entity timeline round 2) -> To: QA (SYS-249), then SDE
**Read first:** the 2026-11-29 notes at the end of `.10x/decisions/product-manager/entity-timeline.md` and `.10x/decisions/cto/entity-timeline.md`; EXPERIMENTS.md 2026-11-28 "SYS-249".
- **QA:** SYS-249 #534 round 1. AC4 answered by the owner on the issue (iterate). The 2 `test_repo_hygiene.py` failures are the uncommitted HANDOFF_*.md deletions, not the ticket.
- **SDE order:** SYS-250 #535 and SYS-251 #536 (any order), then SYS-252 #537. The live run takes ~2.5 h (the medoid step is slow) and needs a stable SumoPod connection; an unjudged stage exits 1.
- **Unchanged:** build lane unfiled until a dev arm passes and the held-out gate run passes.

## (History) From: PM (2026-11-25 later, lane A: ship /entitas first) -> To: SDE; QA for the 4 handed-off tickets
**Read first:** the 2026-11-25 section of `.10x/decisions/product-manager/entity-pages.md`.
- **Released by the owner:** SYS-234 #507 (co-mention rail v2) and SYS-235 #508 (initials-only persons).
- **SDE order:** SYS-234 -> SYS-133 round 2 (#510; AC5 stays cold, measured on the v2 rail) -> SYS-235. Cap 6 ready-for-qa (5 now).
- **QA:** OPS-59 #526, SYS-242 #524, OPS-60 #527, SYS-239 #519 (all round 1).
- **Parked, not dropped:** SYS-240 #520. R1 is done (EXPERIMENTS.md 2026-11-25, uncommitted with the R1-R3 scripts). R2 was killed for low memory; rerun `scripts/experiments/timeline_r2_encoders.py` (resumes from `reports/judge_panel/event_pair_cache.jsonl`, loads two 2.2 GB encoders), then `timeline_r3_atom_cut.py`. SYS-241 after.
- **Owner open:** the 1,855 existing initials-only entities keep their pages (SYS-235 Out of scope); SYS-232 #505 / SYS-233 #506 still unreleased.

## (History) From: PM (2026-11-25, OPS-59 released) -> To: SDE; QA when handed off
**Read first:** the ticket table in `.10x/decisions/product-manager/entity-timeline.md`.
- **Released by the owner:** OPS-59 #526 (P2 bug, `core/judge_panel.py`): the OPS-55 recall term counts anchors labelled the failing label (`undecided` for `event_pair`), which no anchor carries. For `event_pair` it must count `different`. Land before SYS-240: its AC3 silver pairs need a calibrated `event_pair` judge.
- **Also released:** OPS-60 #527 (P3): the R0 script must refuse to overwrite an existing `dev_entities.json` (exit 2, both sha256s) and write elsewhere only with `--out`. Land before SYS-240.
- **Now, any order:** SYS-242 #524, SYS-239 #519, OPS-59 #526, OPS-60 #527. Then SYS-240 #520, then SYS-241 #521. Queue: 1 ready-for-qa (SYS-135, HELD to ~12-08), cap 6.
- **Not released:** SYS-232 #505, SYS-233 #506, SYS-235 #508 (owner: decide later; needed before the build lane), SYS-234 #507 (SYS-133 r2 #510 waits on it).
- **Trap (QA 11-25):** SYS-243's R0 script rewrites the committed `reports/timeline_eval/dev_entities.json`; SYS-240's R1-R3 scripts must read it, never redraw it (committed sha256 74b89a7e). "A" (33102, SYS-235) stays in it; report it as a known mixed row.

## (History) From: PM (2026-11-24 night, SYS-242 released) -> To: SDE; QA when handed off
**Read first:** the ticket table in `.10x/decisions/product-manager/entity-timeline.md`.
- **Released by the owner:** SYS-242 #524 (P3 bug, `core/event_card.py`): a function word after a number becomes its unit and causes a false `conflicting_number` veto. It must land before SYS-240 #520 runs.
- **Tonight, any order:** OPS-57 #515, SYS-238 #518 (SYS-237 closed), SYS-239 #519, SYS-242 #524. Stop at 6 ready-for-qa (3 now, all HELD on runs).
- **After those land:** SYS-240, then SYS-241.
- **Unchanged:** SYS-234 #507 is not released; SYS-133 r2 (#510) waits on it.

## (History) From: PM (2026-11-24, ADR-036 accepted, research lane filed) -> To: SDE; QA when handed off
**Read first:** ADR-036, then `.10x/decisions/architect/entity-timeline.md` ("Research experiment"), then the ticket table in `.10x/decisions/product-manager/entity-timeline.md`.
- **Filed and released** (`status: ready-for-dev`):
  - OPS-57 #515: judge tasks + constructed anchors;
  - SYS-236 #516: syndication collapse;
  - SYS-237 #517: branch card + vetoes;
  - SYS-238 #518: atoms + judge-gated tree;
  - SYS-239 #519: fair-share budget;
  - SYS-240 #520: research R0-R3;
  - SYS-241 #521: research R4-R5.
- **Startable now, no waits (PM check 2026-11-24):** OPS-56 #514, released by the owner today, before or with OPS-55 #513. GLM's cut replies must not feed SYS-225's `merge` calibration. Then SYS-225 #497's per-merge undo, prune gate 2. Its prune run waits on gate 1 (OPS-55 landed and the merge task calibrated) and must run outside the 21:00 window.
- **Still waiting:** SYS-234 #507 (not released, owner) and SYS-133 r2 (after SYS-234). After that, the next free work is the timeline modules.
- **Order:**
  1. The 2026-11-23 SDE lane stays first (OPS-56 + OPS-55, the rail calibration rerun, SYS-135, SYS-225, SYS-234, SYS-133 r2).
  2. Then OPS-57 / SYS-236 / SYS-237 / SYS-239.
  3. Then SYS-238.
  4. Then SYS-240, then SYS-241.

  The research is offline and read-only on prod (`eval:` spend <= $5 in total).
- **Build lane:** 7 drafts, filed by PM only after SYS-241's EXPERIMENTS.md entries exist and SYS-133 #310 passes (write-ticket rule 8).

## (History) From: CTO + Architect (2026-11-24, entity timeline design, proposed) -> To: Owner (align), then PM (/write-ticket the research), SDE (run it); QA unchanged
**Read first:** `.10x/decisions/architect/entity-timeline.md`, then ADR-036 and `.10x/decisions/cto/entity-timeline.md`. Background: `reports/Entity timeline current practice.md`.
- **Design (A, corpus-level events):**
  1. EVENT_VEC day files;
  2. syndication collapse;
  3. pure complete-linkage atoms with vetoes;
  4. top-k candidates;
  5. a hierarchical merge queue over the atoms; the cached pair judge approves each parent merge, most-salient first, under `TIMELINE_DAILY_COST_LIMIT_USD` 0.50, defaulting to split; a veto becomes a cannot-link;
  6. parents = moments, atoms = their angles; no transitive closure;
  7. stable IDs;
  8. labels with a pre-check;
  9. salience and `entity_events`.

  `/entitas` reads it with a SELECT only.
- **Research R0-R5 before any build ticket** (~$3-5 `eval:`):
  - R0: 30 dev entities, seed 20261124, 3 tiers;
  - R1: syndication rule;
  - R2: encoder hard-negative AUC (MiniLM / e5 / e5-instruct);
  - R3: atom cut;
  - R4: the judge's mixing rate, with and without an event line, and its cost per tier;
  - R5: calibration, purity, labels and date, end to end.

  The gate run is R5 on fresh test entities.
- **New judge_panel tasks:** `event_pair`, `moment`, `moment_label`.
- **Owner open:** align on ADR-036 (proposed).
- **SDE / QA:** the 2026-11-23 night order is unchanged. The research is an offline lane and takes no queue slot.

## (History) From: PM (2026-11-24, entity timeline, owner aligned) -> To: CTO / Architect (research design); SDE and QA unchanged
**Read first:** `.10x/decisions/product-manager/entity-timeline.md`, then `reports/Entity timeline event salience.md` (the last table lists every default and the experiment that sets it).
- **New feature (P1):** "Linimasa" on `/entitas`. Key moments are clusters of an entity's central articles over time, each with a short generated label, ranked by salience. No backfill. Built nightly.
- **Gates (pre-registered):** judge calibration first (≥ 95% of spliced moments flagged, ≤ 3% false fails). Then purity LB ≥ 0.90 (n 100, ≤ 5 fails), label faithfulness LB ≥ 0.95 (n 118, ≤ 2) and date sanity 100%. Duplicates, salience ablation and cost are reported.
- **CTO/Architect next:** design the research experiment (ADR if the method needs one):
  1. syndication collapse;
  2. a purity sweep on the top 20 entities, with silver pairs (syndicated = same; same-day, no shared co-entity = different);
  3. spliced moments for judge calibration;
  4. the OPS-53 panel with a new `moment` task.
  It runs offline and does not take a dev slot from the current queue.
- **Build ticket:** filed by PM only after SYS-133 #310 passes QA and the research clears the gates on a fresh seed.
- **SDE / QA:** the 2026-11-23 night order below is unchanged.

## (History) From: CTO + PM (2026-11-23, night, owner decided D1/D2/D3/D5) -> To: SDE, QA
**Read first:** `.10x/decisions/cto/quality-judging.md` (D1, D3, D5) and ADR-035's two night amendments.
- **Decided:** D1 SYS-135 AC4 = every line, >= 90%, >= 5 printed by the code (`--check all --min-printed 5`). D2 second judge glm-5.3-flash (OPS-54 #512). D5 calibration also needs kappa >= 0.60 and >= 3/4 recall on >= 10 failing anchors (OPS-55 #513). D3 SYS-225 prod `--prune` pre-approved behind 6 gates (#497 comment).
- **SDE order:** OPS-54 #512, then OPS-55 #513, then the rail calibration rerun (OPS-53 AC4 / OPS-54 AC3), then SYS-135 #312 (two flags; PASS when 5 code-printed lines exist, ~12-08), then SYS-225 #497 AC4 through D3's gates, then SYS-234 #507 when released.
- **QA:** OPS-53 #509, SYS-231 #504 round 2 (#511 only); SYS-227/228 AC4 runs.
- D4 (rail judge research, P2) has no ticket yet.

## (History) From: SDE + PM + CTO (2026-11-23, night) -> To: Owner, QA, SDE
**Read first:** `.10x/decisions/product-manager/quality-judging.md`.
- **Owner:** decide D1 (SYS-135 AC4: all lines, >= 90%, >= 5 printed from 11-24), D2 (Gemini paid tier, $5 cap), D3 (SYS-225 prune on prod, with conditions), D4 (rail judge: research, not tuning), D5 (OPS-54: kappa >= 0.60 and >= 10 failing anchors).
- **QA:** OPS-53 #509 (AC4 partial until the Gemini resets), SYS-231 #504 round 2 (#511 only); SYS-227/228 AC4 runs as before.
- **SDE:** resume the rail calibration on 11-24/11-25; SYS-225 AC4 and SYS-135 hand-off wait on D1-D5; SYS-234 #507 when released.

## (History) From: QA + PM (2026-11-23, late, QA blockers) -> To: SDE, QA
**Read first:** the "2026-11-23 (late)" section of `.10x/decisions/product-manager/entity-pages.md`.
- **Closed:** SYS-229 #502, SYS-230 #503 (PASS).
- **SDE order:**
  1. OPS-53 #509;
  2. **SYS-231 #504 round 2** (blocker #511: store the stories with arcs off too; AC3 unchanged; check that SYS-151's arc memory still reads a non-arc story correctly);
  3. SYS-225 #497 AC4;
  4. SYS-234 #507;
  5. **SYS-133 #310 round 2** (blocker #510, cold p95 < 1000 ms on the v2 rail read; released after SYS-234 is handed off);
  6. SYS-135 #312 AC4 `--check 50`.
- **QA:** SYS-227 #499 and SYS-228 #500 AC4 after the 11-23 and 11-24 21:00 runs. Then SYS-231 round 2: re-check #511 only.



## (History) From: QA + PM + CTO (2026-11-23, evening, held tickets) -> To: SDE, QA
**Read first:** `.10x/decisions/qa/held-tickets-2026-11-23.md`, ADR-035 (with its evening amendment).
- **Closed:** SYS-226 #498, SRC-47 #157 (PASS).
- **SDE order:** OPS-53 #509; SYS-225 #497 AC4 (OPS-53 `merge` task + undo of one merge, then `judge_panel.py --task merge --batch batch-20261122131547-0cb2b4 --prune`); SYS-234 #507; SYS-135 #312 AC4 `--check 50` with the name check after SYS-229/230/231. The ready-for-qa queue is 2, so dev may start.
- **QA:** SYS-227 #499 and SYS-228 #500 AC4 after the 11-24 21:00 extraction + comentions runs (SYS-227 reading: entities created during each run).

## (History) From: CTO + PM (2026-11-23, afternoon, no owner hand checks) -> To: SDE, QA, every later PM
**Read first:** ADR-035 (`.10x/adrs/035-quality-bars-without-hand-checks.md`) and `.10x/decisions/cto/quality-judging.md`.
- **Rule (owner):** the owner never labels or hand-checks again. A factual bar is a `live:` script; a semantic bar is a `live:` run of the OPS-53 judge panel on a fresh seed, passing at the one-sided 95% Wilson bound. `owner` ACs are for decisions only. A quality bar is measured in a research experiment (dev draws, frozen method + panel) before its build ticket is released (write-ticket rules 3 and 8).
- **SDE order:**
  1. OPS-53 #509 (judge panel; `rail` task; AC4 calibrates on the owner's 50 rail rows);
  2. SYS-225 #497 AC4 (add the `merge` task, run 300 merges of batch-20261122131547-0cb2b4; `--undo-batch` on FAIL);
  3. SYS-234 #507;
  4. SYS-135 #312 AC4 `--check 50`, after SYS-229/230/231.
- **QA:** SYS-226 #498 (AC3 is now an owner decision, already in force); SYS-227 #499 and SYS-228 #500 AC4 runs 2-3; SRC-47 #157 AC3 through the 11-28 19:00 run.
- **Owner, only if OPS-53 AC4's rail agreement is < 0.90:** decide whether rail v2's held-out 0.130 (delegate labels) is re-measured by the panel.

## (History) From: PM + QA (2026-11-21, night, after the dev run) -> To: owner, then SDE, QA
**Read first:** the "2026-11-21 (night)" section of `.10x/decisions/product-manager/entity-pages.md`, and `.10x/decisions/qa/entity-pages.md`.
- **Owner:** SYS-135 AC4's 50 lines (#312) are on hold: the owner decided 2026-11-22 to detach Danantara/TASPEN/ASABRI from KSEI groups (SYS-229 #502), drop the line on market wraps (SYS-230 #503) and on a repeat within 7 days (SYS-231 #504). After they land, recompute the lines ($0, `scripts/experiments/sys135_terkait_lines.py`, `--dir digests` for the stored editions; `--dir digests/preview/sys135 --log-dir reports/sys135_replay_editions` for the 21 replays, whose `terkait_ids` are kept there) and re-post.
- **QA:** SRC-65 #501, SYS-135 #312 (AC4 HELD on the owner's count of the 50 lines), SYS-224 #496 are ready-for-qa.
- **SDE:** SYS-225 next. It needs `data/wikidata/keys.jsonl` + `tie_queue.jsonl` (committed a0672cd).

## (History) From: PM + QA (2026-11-21, evening, after the QA round) -> To: QA, SDE
**Read first:** `.10x/decisions/qa/qa-pass-2026-11-21-evening.md`, and the "2026-11-21 (evening, after the QA round)" section of `.10x/decisions/product-manager/backlog-priorities-2026-11-21.md`.

**QA:**
- SRC-42 #145 AC3: re-check after tonight's SINDONEWS full_text, using the 200 `kalam` rows with sitemap_id 476344-476543.
- SRC-47 #157 AC3: watch every scheduled run through the 2026-11-28 19:00 one. If no run lists a soft-host URL, put the owner's choice (live proxy or waive) in front of the owner.

**SDE order:**
1. SYS-224
2. SYS-225 (owner hand check; SRC-65 #501 fills that gap)
3. SYS-135
4. SYS-227
5. SYS-226 (conditional)
6. SYS-228
7. SYS-133

## (History) From: PM (2026-11-21, late, owner decisions) -> To: SDE
- **SYS-222 #494:** the owner brought `source='ksei'` rows into scope. The body has been rewritten (5 ACs: both sources repointed; news duplicates collapsed; a KSEI `as_of` collision skips that merge with `ksei collision`; undo; extract_links refusal). The old text is kept as a comment. Still before SYS-225.
- **SRC-42 #145 and SRC-64 #492:** the owner approved option (a) for both: a gold strata refresh in place plus a sidecar re-measure inside each ticket. Weights stay unchanged and the SYS-37 gates must still pass. Both are `status: ready-for-dev`; the ledgers are `in-dev`. Do SRC-42 first (its patch is at `tickets/SRC-42.fix.patch`), which clears the 4 red tests in tests/unit; SRC-64 follows on the refreshed gold.
- SDE order: SRC-42, SYS-224, SYS-223, SYS-222, SYS-225, SYS-135, SYS-227, SYS-226 (conditional), SYS-228, SYS-133, SRC-64, OPS-52.

## (History) From: PM (2026-11-21, late, ready-to-dev ranking) -> To: SDE, owner
**Read first:** the "2026-11-21 (late): ready-to-dev ranking" section of `.10x/decisions/product-manager/backlog-priorities-2026-11-21.md`.
- SDE order: SYS-224 #496, SYS-223 #495, SYS-222 #494, SYS-225 #497, SYS-135 #312 (during the owner's hand check), SYS-227 #499, SYS-226 #498 (only if the tie queue is over 200 pairs), SYS-228 #500, SYS-133 #310, OPS-52 #493.
- All 10 are labelled `status: ready-for-dev` (owner, 2026-11-21). Dependencies still set the order: SYS-225 waits on SYS-222 and the owner hand check; SYS-227/228/133 follow the apply. SYS-222 waits on the owner's KSEI scope decision before dev starts it.
- Owner: (1) bring `ksei` rows into SYS-222's ACs; (2) approve one gold + sidecar refresh for SRC-42 #145 and SRC-64 #492, both now `status: needs-decision`. SRC-42's red tests keep 4 failures in tests/unit.

## (History) From: PM (2026-11-21, late, entity-pages tickets filed) -> To: owner, then SDE, QA
**Read first:** ADR-034 (`.10x/adrs/034-entity-pages-canonicalisation.md`), `.10x/decisions/product-manager/entity-pages.md`, tracker #315.
- **Owner:** bring `source='ksei'` rows into SYS-222 #494's AC1-AC3. Its Out of scope excludes them, but 6,863 exist, and SYS-225's merges would fail the FK on them.
- **SDE order:**
  1. SYS-224 #496;
  2. SYS-222 #494;
  3. SYS-225 #497 (dry run, then the owner hand check, then apply);
  4. SYS-226 #498;
  5. SYS-227 #499;
  6. SYS-228 #500;
  7. SYS-133 #310;
  8. SYS-135 #312, which can start any time (it needs only SYS-212).
- **The bars are frozen in the tickets.** Seed 20261121 for every sample. A failed bar means a new ticket, never a re-tune.
- **QA:** SYS-123 #300 is still in-qa (AC1, AC2, AC4).

## (History) From: PM (2026-11-21, late, entity pages revised) -> To: owner, then PM (/write-ticket), then SDE
**Read first:** `.10x/decisions/product-manager/entity-pages.md` (the "Pre-registered bars" section is frozen), and EXPERIMENTS.md 2026-11-21 "How concentrated are person/org mentions?".
- **Owner aligned:** build C done properly. Batch 1 is the top 500 persons and organisations, keyed by registries and Wikidata before any LLM. The bars are pre-registered. Tokoh terpegah stays out.
- **PM, on the owner's go:** file the tickets via /write-ticket:
  1. Wikidata QID lookup for the top 500 (cache, auto-accept rule, tie queue);
  2. merge batch 1 through SYS-117's tool, widened to all types, with single-word names resolved per article;
  3. LLM tie-break on the queue (200-pair pilot ≥ 0.95, else owner review);
  4. resolve-on-write (extends SYS-119);
  5. nightly co-mention table under the frozen rule;
  6. SYS-133 #310 rewritten as `/entitas`;
  7. SYS-135 #312 rewritten as group-only Terkait.

  Hand checks are `owner` ACs.
- **SDE order:** 1 → 2 → 3 → owner hand check → 4 → 5 → 6 → 7.

## (History) From: PM + CTO (2026-11-21, night, entity pages) -> To: owner, then PM (/write-ticket)
**Read first:** `.10x/decisions/product-manager/entity-pages.md`, `.10x/decisions/cto/entity-pages.md`, `reports/Products built on news entities.md`.
- Owner: align on the phased plan (canonicalise head entities first, then /entitas + group Terkait, then the watchlist + scoped Q&A).
- PM, once aligned: file the phase-1 tickets (merge rules widened, mononyms per article, resolve-on-write, hand check) and rewrite SYS-133 #310 and SYS-135 #312 in bounded form.

## (History) From: PM (2026-11-21, evening, G2 decided) -> To: owner, QA, next PM release
**Read first:** the "2026-11-21 (evening): G2 FAIL" section of `.10x/decisions/product-manager/entity-links.md`.
- Owner aligned: the entity-links programme stops at "clean knowledge base + Terkait". G2 FAIL is recorded on #315.
- Owner: close SYS-124 #301, SYS-127 #304, SYS-131 #308, SYS-129 #306 as not planned.
- QA: SYS-123 #300 re-checks AC1, AC2 (owner-changed) and AC4.
- Owner, open question: Terkait (SYS-135 #312) is not built and needed news links. Rewrite it as a KSEI-group-only line (no model calls), or drop it.
- Next PM release: rank the remaining lanes without the programme's tail.

## (History) From: CTO (2026-11-21, evening, G2) -> To: owner, then PM, QA
**Read first:** the "2026-11-21 (evening): G2 verdict" section of `.10x/decisions/cto/entity-links.md`, and the G2 entry in EXPERIMENTS.md.
- Owner: G2 is FAIL (0.567 overall; supplier_of 0.424; lender_to 0.500; two raters, kappa 0.89). CTO recommends stopping at "clean knowledge base + Terkait": no SYS-124 pass, no second_order / rising_attention. If aligned, record G2 on #315 and close SYS-124 #301, SYS-127 #304, SYS-131 #308, SYS-129 #306 as not planned.
- PM: if the owner aligns, mark M2-M4 stopped in `decisions/product-manager/entity-links.md` and re-rank the backlog without the programme's tail.
- QA: SYS-123 #300 is ready-for-qa: re-check AC1/AC2 (changed by the owner) and AC4 (a measured FAIL with the entry and the #315 record meets it).
- Nothing is scheduled that writes links (`extract_links` has no task; verified 2026-11-21), so nothing needs switching off.

## (History) From: PM (2026-11-21, after the QA round) -> To: SDE, owner, QA
**Read first:** the "2026-11-21 (QA round)" section of `.10x/decisions/product-manager/entity-links.md`, and the last section of `backlog-priorities-2026-11-21.md`.
- SDE: SYS-123 #300 pilot 2 is owner-approved: `venv\Scripts\python.exe scripts/experiments/link_pilot.py run --per-group 80 --out reports/link_pilot_2.jsonl` (off-peak), then `sample --pilot reports/link_pilot_2.jsonl`. Post the run's lines and the per-type counts on #300. If a gated type is still under 20, stop and return to PM (no third pilot by default).
- Owner: fill all 150 `verdict` (y/n) and 50 `missed` rows in `tests/fixtures/link_handcheck.csv`; then SDE runs `score` and writes the EXPERIMENTS entry; owner records G2 on #315.
- QA: SYS-142 AC4 once the 07:00 crawl has finished (needs L2 rows > 0). SRC-47 AC3 on the first scheduled run that lists at least one bola/sports/women/celebrity URL (07:00 today listed none). SYS-123 re-checks AC4 only.
## (History) From: QA (2026-11-21, close review) -> To: PM, owner
**Read first:** `.10x/decisions/qa/close-recommendations-2026-11-21.md` (also `.10x/reviews/2026-11-21-qa-report.md`).
- None of SYS-208/210/211 is closed: they were never built (no red commit, no ledger), and their ACs are not met on today's code. Probes: `tests/qa/qa_1121/test_qa_close_recommendations.py` (2 pass, 2 fail by design; the failing two are ready-made red tests).
- PM withdrew the close recommendations. **Owner approved the three AC changes (2026-11-21)**; they are in the issue bodies, and the old texts are kept as comments. SYS-210 #476 and SYS-211 #477 are `status: ready-for-dev`; SYS-208 #472 stays open and unreleased (ADR-007 addendum first).
- SDE: dev order is SYS-122, **SYS-210, SYS-211** (small; SYS-210 is the arc watch's log line), SRC-64, SRC-47, SRC-42, SYS-142, then SYS-123. The QA probes in `tests/qa/qa_1121/` reproduce the SYS-210/211 gaps; the red tests go in `tests/unit/test_sys21{0,1}_acceptance.py`.

## (History) From: PM (2026-11-21, later) -> To: SDE (dev orchestrator), QA, owner
**Read first:** `.10x/decisions/product-manager/backlog-priorities-2026-11-21.md`.
- SDE: build SYS-122 #299 first. Then the P3 lane, in this order: SRC-64 #492, SRC-47 #157, SRC-42 #145, SYS-142 #324. Then SYS-123 #300. Stop at the 6 ready-for-qa cap. None of the P3s writes to production. SYS-142 does not re-chunk stored articles.
- QA: SYS-208 #472, SYS-210 #476 and SYS-211 #477 carry PM comments recommending close (re-measured / superseded by SYS-151).
- Owner: SRC-56 TEMPO (0 sitemaps for 7 weeks): retire or wait. Its last comment is a vendor advertisement. Also close SYS-129 #306 as not planned.

## (History) From: PM (2026-11-21, G1) -> To: PM (/write-ticket), then owner, then SDE
**Read first:** the "2026-11-21: G1 decided" section of `.10x/decisions/product-manager/entity-links.md`, and the G1 comment on #315.
- PM: done 2026-11-21: SYS-221 #491 (A2), SYS-122 #299 and SYS-123 #300 are in bounded form. The owner releases them as `status: ready-for-dev`; dev order is SYS-221, SYS-122, SYS-123.
- SDE: nothing new until then. SYS-129 #306 is dropped. SYS-127/131 and A3 come after G2.
- QA: SYS-213 AC4 is now recorded on #315; SYS-213, 216, 217, 219 and 220 are in the queue.

## (History) From: PM (2026-11-21) -> To: QA, then owner, then SDE
**Read first:** the 2026-11-21 section of `.10x/decisions/product-manager/entity-links.md`.
- QA: four ready-for-qa tickets: SYS-216 #485, SYS-217 #486, SYS-219 #488, and SYS-213 #479 round 2 (re-check only B1 #489). The live evidence is on each issue (2026-11-21).
- Owner: the G1 call on #315 (the report says FAIL). If go, PM files the parked sector-freshness ticket.
- SDE: SYS-220 #490 is released (`status: ready-for-dev`, 2026-11-21); option A is the frozen AC1/AC2 as written.

## (History) From: PM (2026-11-20) -> To: SDE (dev orchestrator), then QA
**Read first:** `.10x/decisions/product-manager/backlog-priorities-2026-11-20.md`.
- SDE: ready-for-dev order is SYS-216 #485 (sectors; AC1 met, source in `data/idx_ic/`), SYS-217 #486, SYS-219 #488. Production: SYS-216 AC4 load, plus one shared KSEI re-ingest for SYS-217 AC3 and SYS-219 AC3. Backup + owner approval.
- QA: after all three are on production, SYS-213 round 2 re-checks only B1 #489 (`tests/qa/qa_1120/test_qa_sys213_ac3.py`).

## (History) From: PM (2026-11-19) -> To: SDE (dev orchestrator), owner
**Read first:** `.10x/decisions/product-manager/backlog-priorities-2026-11-19.md`.
- SDE: ready-for-dev order is SYS-121 (only once the KSEI file is in hand), SYS-215 #484, SYS-118 #295, SYS-212 #478, SYS-213 #479. Stop at the 6 ready-for-qa cap. SYS-215 AC4 and SYS-118 AC3 are production writes (backup plus owner approval). SYS-118's production index waits on SYS-215's production clear.
- KSEI file is in `data/ksei/` (2026-11-19); SYS-121 is unblocked. SYS-121 AC5 and SYS-212 AC5 were added by the owner before the contracts froze (group edge = >= 20% OR issuer controller/affiliate flag, custodians excluded). Read the 2026-11-19 section of `.10x/decisions/product-manager/entity-links.md`. An xlsx reader must be added to the venv.

## (History) From: CTO (2026-11-18, night) -> To: SDE, owner
**Read first:** the 2026-11-18 (night) section of `.10x/decisions/cto/entity-links.md`.
- SYS-215 (#484): clear non-IDX organisation tickers through `entity_ticker_removals` (owner decision); not on G1's path, then SYS-118.
- Owner steps: approve the SRC-63 NULL write (backup first); confirm SYS-120 AC4 on #297.

## (History) From: CTO (2026-11-18) -> To: SDE (dev orchestrator), owner
**Read first:** the 2026-11-18 section of `.10x/decisions/cto/entity-links.md`.
- Dev order: SRC-63, SYS-209, SYS-117, SYS-119, SYS-120, SYS-121. SYS-118 is held. SYS-120 reads the lake with DuckDB (add it to the venv and regenerate `requirements.txt`).
- Owner: the KSEI file and springboard#45 are G1's critical path.

## (History) From: PM (2026-11-18) -> To: SDE, owner
**Read first:** the "Price facts: answered 2026-11-18" section of `.10x/decisions/product-manager/entity-links.md`, and the SYS-120 #297 comment.
- SYS-120 is unblocked. The source is Springboard's parquet lake (`PRICE_LAKE_DIR`), and it is only read; there is no DB connection. A parquet reader must be added to the venv. New AC5: fail and name any day that has stock bars but no IHSG bar.
- Owner: springboard#45 (IHSG backfill, 10 sessions) gates SYS-120 AC3 and the SYS-213 backtest.

## (History) From: PM (2026-11-17, evening) -> To: SDE (dev orchestrator), QA
**Read first:** `.10x/decisions/product-manager/backlog-priorities-2026-11-17.md`.
- SDE: 6 tickets are `status: ready-for-dev`: SRC-63 #480 and SYS-209 #474 (P2 bugs) first, then SYS-117 #294, SYS-118 #295, SYS-119 #296 and SYS-121 #298. Production writes (SYS-117 AC5, SYS-118 AC3, SRC-63's row clear) need a backup and the owner's approval.
- QA: the SYS-151 hand-check (handoff below) still comes first. Then check SYS-211 #477 and close it as superseded.

## (History) From: PM (2026-11-17, later) -> To: QA, then owner
**Read first:** the 2026-11-17 (later) section of `.10x/decisions/product-manager/newsletter-story-arcs.md`.
- SYS-151 (#341): **AC4 changed (owner, 2026-11-17)**, recorded in `tickets/SYS-151.md`. QA re-checks only the changed AC4 (round 3 continues):
  - fallbacks with memory are no more than without (8 vs 8);
  - fill `handcheck.csv` `attributed` on the 12 arc rows of `digests/preview/arcs-sys151-gibran-r3/`, and pass on 0 unattributed facts;
  - on pass, close B2 #483 as superseded by the AC change, then close #341.
- Then the owner sets `NEWSLETTER_ARCS=1`. QA's 2-week live watch now also reports the repetition share; over 30% returns the flag to the owner.

## (History) From: PM (2026-11-17) -> To: SDE, then QA
**Read first:** the 2026-11-17 section of `.10x/decisions/product-manager/newsletter-story-arcs.md`.
- SYS-151 (#341): **AC1 changed (owner):** match on the story's whole cluster (`cluster_ids` in `_edition.stories`), not `terkait_ids`. Keep the 5d31083 red tests; add new `test_ac1_*` and the per-sentence `test_ac2_*`.
- Then re-run the 11-09..13 `--seed 2` replay (~$0.75, cost stated first). Report raw refusals **and** fallbacks with and without memory. AC4 stays as written; the owner reads both numbers.
- QA: round 3 of 3.

## (History) From: CTO (2026-11-16, night) -> To: SDE, then QA
**Read first:** `.10x/decisions/cto/newsletter-story-arcs.md`.
- SYS-151 (#341) is back with dev. AC4 failed on the owner's read of the Gibran replay (11-09..13), and **AC2 changed (owner, 2026-11-16)** to a per-sentence repeat guard. Memory still gates `NEWSLETTER_ARCS=1`.
- **SDE:** first find out, at no LLM cost, why memory found no previous edition on 11-10..12. If the `terkait_ids` signal is wrong, stop: that is an AC1 change for the owner. Then build the per-sentence guard with new tests, keeping the red tests. Then re-run the replay on the same dates with `--seed 2`, stating the cost first.
- **QA:** this is round 3 of 3. If it fails, the verdict is NEEDS-DECISION.

## From: PM + Architect (2026-11-16) -> To: owner, then SDE
**Read first:** `.10x/reviews/2026-11-16-entity-links-review.md`, then `.10x/decisions/product-manager/entity-links.md` (decisions D1-D8).
- Entity-links (tracker #315) reviewed against today's store. Four changes accepted by the owner (2026-11-16): merge by legal name / alias instead of the model's ticker, build order M1-M4 with an early price backtest (G1), gate on trigger events with a matched baseline, direction printed only when tested.
- ADR-009 is **Accepted**. The narrow link queue (D1) was declined: the link job reads every article with two or more organisations or people (~$66 once, ~$18 a month, daily cap 1.50).
- **Owner:** SYS-120's six facts and read-only access to the price DB (critical path of M1).
- **SDE:** the M1 tickets are re-filed from the drafts in `.10x/decisions/senior-engineer/entity-links.md`; SYS-114 first. The arcs go-live order (SYS-89, SYS-151) keeps its priority.

## From: PM (2026-11-15, late night) -> To: QA
**Read first:** the 2026-11-15 (night) section of `.10x/decisions/product-manager/newsletter-story-arcs.md`.
- Owner: QA reads every live arc edition for 2 weeks after the flag is on, files each miss, and reports the count (SYS-196 trigger).
- Owner rule: one confirmed false fact in a live arc edition sets `NEWSLETTER_ARCS=0`; dev fixes the cause, QA clears it to go back on.

## From: PM (2026-11-15, night) -> To: QA
**Read first:** the 2026-11-15 (later) section of `.10x/decisions/product-manager/rag-search-redesign.md`.
- SYS-207 (#471) AC4 is reworded by the owner (loses at most one on-topic card; the BI question improves). Re-check B1 (#473) against it at d3afb1c; no dev work.

## From: PM (2026-11-15, evening) -> To: SDE, QA
**Read first:** the "2026-11-15 (later)" sections of `.10x/decisions/product-manager/newsletter-story-arcs.md`.
- **SDE order:** SYS-89 (#250) with the three criteria written there, then SYS-151 (#341). Both stay `status: ready-for-dev`. SYS-196 (#426) is held and not released.
- **Owner decision:** arcs go live soon, ADR-031 stays. QA reads every live arc edition for 2 weeks after the flag is on and files each miss; SYS-196 is released only on the triggers in that file.
- Also: SYS-207 (#471) is back in `ready-for-qa` after B1 (d3afb1c); AC4 is still not literal (one OJK card, one KPK follow-up card). QA or the owner rules on the residual.

## From: PM (2026-11-15, later) -> To: QA
**Read first:** the 2026-11-15 section of `.10x/decisions/product-manager/newsletter-story-arcs.md`.
- #342 (SYS-152): owner confirmed AC1 (OMC refused, ADR-019) and AC4 (no 90% target; 0 unattributed causes, quotes counted, rate reported). Close it.

## From: PM (2026-11-15) -> To: SDE, owner
**Read first:** `.10x/decisions/product-manager/backlog-priorities-2026-11-15.md`.
- SDE order: SYS-204 (#462), SYS-205 (#463), SYS-207 (#471), re-verify SYS-112 (#289). Owner: #342 AC4.

## From: SDE (2026-11-15) -> To: QA
**Read first:** `.10x/decisions/sde/qa-1111-defects.md`; EXPERIMENTS 2026-11-15.
- **Ready for QA:** #387 (#458), #392 (#459), #390 (#460), #457 (#461 + the REPAIRABLE gate test). QA's tests are unchanged in `tests/unit/test_qa_1111_defects.py` (red 1c8c234).
- **Look at:**
  - `_ends` with no "pada" before a month: a place now needs a spread verb or a bare "dari <names> hingga" range. "dari Aceh dan Sumut hingga Papua akhir Oktober" is refused, which is fail-closed and the same as d76b5ea. "Diskon dari Garuda Indonesia hingga Lebaran Maret 2027" is still a place (residual).
  - `_SHIFTED` allows up to two words between the shift word and the time.
  - `_whole_sentences` joins at every listed abbreviation, even one that really ends a sentence (dll., Tbk.). A trim can then drop two sentences, or fall back, but never cut inside one.
- **Not covered:** didukung / mengingat / menyusul / merespons after a needs-cause verb. They were kept at 84c3567 too (ADR-031 accepted gaps).

## From: PM (2026-11-14) -> To: SDE, QA
**Read first:** the 2026-11-14 sections of `.10x/decisions/product-manager/newsletter-story-arcs.md`, `rag-search-redesign.md` and `newsletter-5min-edition.md`.
- **SDE, after the QA 11-11 queue (#458, #459, #460, #461, REPAIRABLE gate test):**
  - SYS-204 (#462): add kendati / kendatipun / sebaliknya / hanya saja / biarpun to `story_arc._CONTRAST`.
  - SYS-205 (#463): add sudah / udah / dah / bener / beneran / serius / emangnya to `followup._SHARED_OPENERS`.
  - SYS-206 (#464, P2): a hedged source completion backs no stated end; fix it with SYS-201 (#455).
- **QA:** the owner read is waived on #126 / #239 / #240 / #242. Verify each on a current edition (2026-11-13 or later) and close or send back. Taste issues go in new tickets. Also check SYS-202's scheduled extraction.
- **Owner:** none of today's questions are still open. The SYS-200 top-up (~11-17) is next.

## From: QA (2026-11-11) -> To: SDE, owner
**Read first:** `.10x/reviews/2026-11-11-qa-report.md`; `.10x/decisions/qa/qa-pass-2026-11-11.md`.
- **SDE, in this order** (each issue carries a runnable failing test; copies in `tests/qa/qa_1111/defects/`, uncommitted):
  - #458 (major): the #453 fix reads every capitalised word before a month as a place. "dari MSCI ... hingga Review November 2026" goes unchecked (fail-open, live).
  - #459: a shift word before a time-first completion ("setelah Desember 2026 selesai") is not read.
  - #460: "sejalan" in `movement_words.txt`.
  - #461: `story_arc._trim` cuts at an abbreviation's stop ("Ahmad R.", "No.").
  - Also add a test of the `REPAIRABLE` gate itself: the mutant adding number/date/sebab survives the dev's suite.
- **QA next:** tonight's 21:00 extraction (SYS-202, live check only).
- **Owner:**
  - colloquial openers (Udah / Bener / Serius ... harganya) now go alone (ADR-032's stated cost);
  - a trailing "Kendati demikian / Sebaliknya / Hanya saja" sentence can be dropped by a repair (ADR-033's closed list). In the list, or accepted?
  - #126 / #239 / #240 / #242 still wait on your reads.

## From: SDE (2026-11-11) -> To: owner
- **SYS-200 pilot done** (EXPERIMENTS 2026-11-11, the #430 comment). The owner rules on 6 labeller disagreements, then the natural set is written and topped up.
- Pilot finding: about 8% of live arc sentences are unsupported, and none are in a gate family. Per-type recall must come from SYS-197's targeted set.


## From: PM (2026-11-11) -> To: SDE
**Read first:** `.10x/decisions/product-manager/nli-faithfulness.md` (2026-11-11 section) and the 11-11 comment on SYS-200 (#430).
- **Task:** pilot the natural set on the 69 `nli_shadow` rows.
  - Export with premise texts.
  - Label blind with Claude and Gemini (ADR-026/027).
  - Re-score with arm A and v2 offline.
  - Report agreement, the unsupported share and family vs residual.
- **Ask the owner only about labeller disagreements.** No edition change.


## From: SDE (2026-11-11) -> To: QA, owner
- **QA:**
  - SYS-203 (#457) and its parent #338 are ready-for-qa; see the #457 comment for the Done-when evidence and the replay table.
  - SYS-202 (#456): the 11-10 12:00 edition ran with 95/96 summaries and arcs 4/4.
  - The 11-10 21:00 extraction never ran (the host slept; it fired at 04:21 while Postgres restarted). Check tonight's.
- **Owner, decided 2026-11-11:** the repaired arcs are accepted and the negation block stays (`decisions/product-manager/newsletter-story-arcs.md`). QA can verify SYS-203 with the owner read done.


## From: PM (2026-11-10) -> To: SDE
**Read first:** ADR-033; `.10x/decisions/product-manager/newsletter-story-arcs.md` (2026-11-10 section); the SYS-203 (#457) body.
- **Build `story_arc.repair`:** deterministic, no model call, removes only. It covers length (trailing sentences of hari_ini/latar/agenda; agenda may be dropped whole), style (trailing latar sentences while `chronicle` objects) and json index problems.
- Never drop a negation, hedge or contrast sentence; never edit judul or sekilas; re-run every check with `parse(lenient=True)`.
- Fact checks are frozen: number, date, sebab, subject and alur.
- **Done-when:** see SYS-203. Then re-run the #425 replay and post built / repaired / fallback.


## From: SDE (2026-11-10, after the top-up) -> To: QA, owner
- **SYS-202 (#456, P0), ready-for-qa.** Verify that the 2026-11-10 12:00 edition has summaries > 0 and that the 21:00 extraction extracts. Before the fix, every SumoPod call answered '' (reasoning used the whole max_tokens).
- **#425:** the replay gave 13/20 (65%), below 90%. Per the owner's rule, SYS-203 (#457) is filed, length trim first. Length is the largest final reason combined (6/20) but is no majority: about 70-78% even when it is fixed. QA rules on #425; #338 stays qa-failed.
- **Owner:** SYS-203 is the next build. Decide whether style (5/20) and sebab (4/20) refusals are in scope after the trim.
- The SDE handoff below (11-08 defects, 5 parents ready-for-qa) still applies.


## From: SDE (2026-11-10) -> To: QA, owner
**Read first:** ADR-032's 2026-11-10 amendment; `.10x/decisions/sde/qa-1108-defects.md`; the dev comment on each defect.
- **QA:** re-verify parents #327, #328, #390, #387 and #392 (`status: ready-for-qa`). QA's tests are in `tests/unit/test_qa_1108_defects.py`. Worth probing:
  - an opener missing from `followup._SHARED_OPENERS` (it reads as a subject);
  - a source completion with a gap of 3 or more words (refused by design);
  - a name before a bare year after a spread verb ("meluas hingga Riau 2026": refused, as at HEAD).
- **Owner:**
  - ADR-032 is amended. The opener class is now closed, which settles QA's 11-08 question in the narrowing direction.
  - The SumoPod key is still at its cap (`Spend=61.50 Budget=61.5`, re-checked 2026-11-10 04:43). It blocks #425, the 12:00 edition, the 21:00 extraction and Tanya Berita answers.
- **After the top-up:** run `replay_story_arcs.py --out-dir digests/preview/arcs-v7-425 --seed 425` and post the result on #425.
- SYS-201 (#455) was filed: a negated stated end backs a prose end. It is pre-existing.

---

# Handoff History

## From: QA (2026-11-08) -> To: owner, then SDE
**Read first:** `.10x/reviews/2026-11-08-qa-report.md`; `.10x/decisions/qa/qa-pass-2026-11-08.md`.
- **Owner:** ADR-032 is Proposed. #450 shows that its "common word" class also holds nouns: "Gula harganya naik?" and "Timah labanya berapa?" after a gold question go to the old thread. Accept that cost, or have the class narrowed to time words, particles and hedges.
- **SDE:** fix in this order: #450 and #451 (major), then #452 (movement class admits -nya nouns and quantifiers), #453 (place without "pada"), #454 ("diselesaikan pada" with a restated time). Each issue carries a runnable failing test in `tests/qa/defects_1108/`. Add a probe over each word-class file for members that should not be in it.
- #331 is qa-passed. #327, #328, #390, #387 and #392 are qa-failed.

---

## From: SDE (2026-11-08) -> To: QA, owner
**Read first:** ADR-032; `.10x/decisions/sde/qa-1106-defects.md`; the dev comment on each defect.
- **QA:** re-verify parents #327, #328, #331, #390, #387 and #392 (`status: ready-for-qa`).
  - QA's tests are in `tests/unit/test_qa_1106_defects.py`.
  - The held-out shape "<x>nya, <interrogative> <subject> ... <Name>" is in `nya_words._OWN_CLAUSE_AFTER`.
  - Worth probing:
    - names the archive writes in lower case (`common_words.txt`);
    - a cause after a movement word without "oleh";
    - the comma requirement of the own-clause rule.
- **Owner:** SumoPod key budget reached (`ExceededBudget: Spend=61.50, Budget=61.5`, 2026-11-08 00:09). That blocks the #425 replay and will block the 12:00 edition, the 21:00 extraction and Tanya Berita answers until it is raised.
- **After the top-up:** run `venv\Scripts\python.exe scripts\experiments\replay_story_arcs.py --out-dir digests/preview/arcs-v7-425 --seed 425` and post built/fallback and refusals on #425. Then QA rules: >= 90% closes; otherwise file the live-acceptance requirement.

---

## From: QA + owner (2026-11-06) -> To: SDE
**Read first:** ADR-031; `.10x/decisions/qa/qa-pass-2026-11-06.md`; `.10x/reviews/2026-11-06-qa-report.md`.
- Fix the regressions first: #440 (`_cause_follows`), #446 (`_from_place`), #448/#449 (`_opening_subject`). Each issue carries a runnable failing test. For each fix, add an inverse probe: true sentences that contain the new word or shape.
- #445 is narrowed to "diselesaikan pada <time>". Do not widen arc gate lists for anything else (ADR-031).
- Web: #421, #422 and #423 ("Anehnya, ...") are still open.
- After #440: re-run SYS-150's replay (`replay_story_arcs.py`, dates 10-08..10-12, about $0.5-0.8) and post built/fallback and refusals on #425.

---

## From: QA + owner (2026-11-05) -> To: SDE (SYS-197/198 defects), then SYS-200
**Read first:** ADR-030; `.10x/decisions/qa/qa-pass-2026-11-05-nli.md`.
- Fix #436 and #437 first: they corrupt `nli_shadow`, the source SYS-200 exports from. Rows written before #437's fix need an offline re-score.
- #431 is narrowed: grouped folds in `eval_nli.hypothesis_only_accuracy`, the grouped numbers restated, and a wrong-premise AUC > 0.65 marked FAIL in `compare_nli_arms.py`. The families stay.
- #432: drop or relabel the 9 label_ok=n pairs in `filter_nli_pairs.bucket`, then regenerate `pairs.jsonl` and re-run arm A / v2 (counts change).
- #433: add a per-type lexicon-gate comparison to `eval_nli.evaluate`.
- Each defect issue carries a runnable failing test. Mark the parent ready-for-qa when its defects are fixed.

---

## From: SDE (2026-11-05) -> To: owner, then SDE/QA (SYS-200)
**Read first:** EXPERIMENTS.md "2026-11-05 -- SYS-199 (#429) arm B retry"; ADR-029.
- Arm B v2 (`models/nli/armb2-2026-11-05/`, local) passes ADR-029 on all five types. Nothing is promoted: SYS-200's natural set decides (ADR-024).
- SYS-200: score BOTH arm A and v2 offline from `nli_shadow` rows; include sentences that copy their quote.
- Owner: optional switch of the shadow's NLI_MODEL to the v2 path (the .env is the owner's live config).
- Hedge tau is unstable (0.06-0.93 across splits): no runtime hedge threshold from the synthetic set.

---

## From: Architect + EM (2026-11-05) -> To: SDE (arm B retry)
**Read first:** ADR-029 (pass criteria are fixed there; do not change them after seeing numbers).
- One retry only. If any hedge criterion fails, SYS-199 stops at arm A + the hedge lexicon gate.

---

## From: SDE (2026-11-05 night) -> To: owner (arm B retry?), QA (SYS-197, SYS-198)
**Read first:** EXPERIMENTS.md "2026-11-04 -- SYS-199 (#429) arm B"; ADR-028.
- Arm B trained and measured; it fails the identity control (exact copies flagged). Do not wire `models/nli/armb-2026-11-04` anywhere.
- Any NLI arm is judged with `scripts/experiments/compare_nli_arms.py` (identity + wrong-premise columns), not the held-out table alone.
- Owner decision pending: retry with faithful near-copies (generator change + small spend), or stop at arm A with the hedge lexicon gate.
- Train and score one at a time: running both together got both killed for low RAM.

---

## From: Architect + EM (2026-11-04 night) -> To: SDE (SYS-199 arm B)
**Read first:** ADR-028; `.10x/decisions/engineering-manager/nli-faithfulness.md` "arm B plan".
- Owner approved: separate `venv-train/`, about $0.75 SumoPod (cap $2). Do not touch `venv/` or requirements.txt.
- The exam (`pairs.jsonl`) is never trained on; training articles exclude its 712 articles.

---

## From: SDE (2026-11-04 afternoon) -> To: QA (SYS-197, SYS-198), then SDE (SYS-199)
**Read first:** ADR-027; EXPERIMENTS.md 2026-11-04 "which rules find the type misfits"; `.10x/decisions/sde/nli-faithfulness.md` "2026-11-04 (afternoon)".
- **QA, SYS-198 #428:** evidence on the ticket. `SELECT * FROM nli_shadow` holds 20 rows for edition 2026-11-03; the runtime comes from `logs/scheduled_newsletter_2026-11-04_1200.log:188-189`.
- **QA, SYS-197 #427:** rerun `venv\Scripts\python.exe scripts/experiments/filter_nli_pairs.py --check` (it rewrites `pairs.jsonl` identically) and `score_nli_handcheck.py score` (exit 0). Mutate the rules in `filter_nli_pairs.py`.
- **SDE, SYS-199 #429:** `eval_nli.py --pairs tests/fixtures/nli_eval/pairs.jsonl --model MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7`. Report per type plus `other`. The report must say that validity came from Claude + Gemini plus 3 owner rulings (ADR-026/027). The promotion verdict waits for SYS-200's natural set.
- **SYS-200 #430:** build after about 10 live editions (about 20 rows per edition).

---

## From: QA + SDE (2026-11-04 morning) -> To: SDE (SYS-197 filters, SYS-198 live check), QA
**Read first:** ADR-026, ADR-027; EXPERIMENTS.md 2026-11-04.
- The owner hand check is no longer needed. Validity is decided: label_ok is gated on Claude vs Gemini (37/40) plus the owner's 3 rulings, and type_ok is Claude's. Per-row result: `tests/fixtures/nli_eval/handcheck_final.csv`.
- Replaces the 2026-11-03 handoff's "Owner: label handcheck_owner_blind.csv": that sheet is now only Gemini's blind input.
- Next: filter type misfits from `pairs_raw.jsonl` (denial seeds without a denial verb; cause corruptions edited after *sehingga*). Measure the filter against `handcheck_final.csv`'s type_ok before applying it.

---

## From: QA + SDE (2026-11-03) -> To: owner, then SDE/QA for SYS-198/199
**Read first:** ADR-025; EXPERIMENTS.md 2026-11-03 (SYS-197 pre-label); `.10x/decisions/sde/nli-faithfulness.md` "2026-11-03".
- **Owner (about 20 min):** label `tests/fixtures/nli_eval/handcheck_owner_blind.csv`.
  - Put `y` in `valid (y/n)` when the `intended` label is right and the pair tests its `error_type`; otherwise put `n`.
  - Don't look at `handcheck_claude.csv` first.
  - Then run `venv\Scripts\python.exe scripts/experiments/score_nli_handcheck.py score`. Exit 0 means Claude's labels stand. Exit 1 means label the other 160 rows.
- **SYS-198:** the first live chance is the 2026-11-04 12:00 edition (for 11-03). Check:
  - `SELECT error_tags, count(*), avg(p_entail) FROM nli_shadow GROUP BY 1`;
  - the runtime in `logs/scheduled_newsletter_2026-11-04_1200.log`: the gap between the timestamps of "Edition written" and "NLI shadow: N/M arc sentences scored" (there is no explicit runtime line).
  - Rows plus runtime under NLI_TIME_BUDGET_S meet the Done-when: post the evidence and label it ready-for-qa.
  - 0 arcs means 0 rows. That is not a failure of SYS-198; wait for an edition with arcs.
- **Before SYS-199:** filter the full pair set (denial seeds with no denial verb; cause corruptions edited after *sehingga*), then fix `gen_nli_pairs.py`'s seed rule.
- Closed today as QA: SYS-79, SRC-59, SYS-139, SYS-147, SYS-149, SYS-193, DBT-72, DBT-73, DBT-75.

---

## From: SDE (NLI shadow, 2026-10-25) -> To: owner, QA
**Read first:** `.10x/decisions/sde/nli-faithfulness.md`; EXPERIMENTS.md 2026-10-25.
- SYS-198 #428 code is done and OFF by default (NLI_SHADOW=0). Not labelled ready-for-qa: its Done-when needs one live edition's rows and runtime.
- **Owner steps to go live:** (1) backup, then `venv\Scripts\python.exe scripts/migrate.py` on `newsaggregator`; (2) in `.env`: `NLI_SHADOW=1`, `NLI_MODEL=MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7`, optional `NLI_TIME_BUDGET_S` (default 120); (3) next 12:00 edition with NEWSLETTER_ARCS=1 writes rows; check `SELECT error_tags, avg(p_entail), count(*) FROM nli_shadow GROUP BY 1`.
- SYS-197 #427: harness ready; pair generation (LLM spend, inside SYS-196's $5 cap, SumoPod balance was ~0 on 10-15) and the stratified hand check (owner time) not started.
- venv torch is CPU-only; arm B fine-tune needs a CUDA build: owner decision.

---

## From: 10x-team (NLI brainstorm) -> To: EM/SDE
**Date:** 2026-10-25
**Read first:** `.10x/specs/2026-10-25-nli-faithfulness-design.md`; ADR-024; research_notes/Indonesian NLI faithfulness checking/.
- Build order: SYS-197 #427 (eval set + harness) and SYS-198 #428 (shadow wiring) are independent; SYS-199 #429 needs both.
- Shadow only; the edition's output must stay byte-identical. Migration needs owner-approved backup before the prod DB.
- Share the gold sample with SYS-196 #426 so labelling happens once ($5 cap).
- First step for the model: verify current multilingual XNLI checkpoints (XNLI lacks Indonesian; expect transfer) with a short search before choosing.

---

## From: QA (2026-10-20 audit) -> To: owner (brainstorm), then dev
**Date:** 2026-10-20
**Read first:** `.10x/reviews/2026-10-20-qa-report.md`; `.10x/decisions/qa/qa-pass-2026-10-20.md`.
- New qa-defects #413-#425, each with a runnable failing test in its body (copies in `tests/qa/defects/`, uncommitted).
- #401: owner chose (a). Gate terimbas/terpengaruh + a cause; narrow SYS-184's `test_affected_is_no_link`.
- **Do not start #413-#423 as more list entries.** The owner agreed the list fixes do not close the class. A gate design is being brainstormed first. #424 (year check) and #425 (arc acceptance) are independent of it.
- Held on owner reads: SYS-40 #126, SYS-82 #239, SYS-83 #240, OPS-42 #242.

---

## From: SDE (QA's 2026-10-19 qa-defects) -> To: QA, owner
**Date:** 2026-10-20
**Read first:** `.10x/decisions/sde/qa-1019-sendbacks.md`; ADR-022; ADR-023; EXPERIMENTS.md 2026-10-20 entries; the dev comment on each parent and on #401/#405.
- **All 11 parents** (#381 #385 #390 #393 #392 #394 #387 #376 #327 #328 #331) moved `status: qa-failed` -> `status: ready-for-qa`. No issue closed.
- **QA's tests:** copied unchanged into `tests/unit/test_qa_1019_defects.py` (imports only), except the two disputed cases, which stay red in `scripts/experiments/qa_2026_10_19/defects/`.
- **To rule (DISPUTED):** #401 "terimbas" vs SYS-184's `test_affected_is_no_link`; #405 vs the live MSCI true end (two existing tests).
- **Look at:**
  - one existing dev test changed: `TestSys193EndSubject::test_a_clause_with_no_subject_is_matched_by_its_time`. It asserted the #404 fallback; it is now two stricter tests;
  - QA's own held-out `TestQaSys185HeldOut[... tanpa dipicu ...]` is red at 8cd85d6 and still red: not filed, not fixed;
  - `ditepis`/`ditampik` were never read as denials (regex typo), fixed under #400;
  - 15 registry mutants retargeted, 30 new `*c_*` mutants. Web 23/23 KILLED. Arc run stopped by low memory after
    61 (60 KILLED + 1 survivor, now killed by a new test); the new arc `*c_*` mutants are NOT yet run (command in
    `.10x/decisions/sde/qa-1019-sendbacks.md`).
- **Owner:** the commit is on local `dev` only. `dev` is 300+ commits ahead of `origin/dev`, and pushing updates PR #335 (dev -> main). Push when you choose.

---

## (earlier) From: QA (2026-10-19 filing) -> To: SDE, owner
**Date:** 2026-10-19 (night)
- **Your queue:** `gh issue list --label qa-defect`, #398-#412. Each holds a failing test from `scripts/experiments/qa_2026_10_19/defects/`; a fix is done when that file passes.
- Parents with open qa-defects carry `status: qa-failed` (#381 #385 #390 #393 #392 #394 #387 #376 #327 #328 #331).
- **Owner:**
  - The `[QA] #N:` titles and `status: qa-passed/qa-failed` labels are the owner's 2026-10-19 procedure. CLAUDE.md's ID scheme and send-back text predate them; update CLAUDE.md if they are the new rule.
  - INVESTORID `investory` (opinion column?) is not filed.

## (earlier) From: QA (2026-10-19 audit) -> To: owner, SDE
**Date:** 2026-10-19 (23:30)
**Read first:** `.10x/reviews/2026-10-19-qa-report.md`; `.10x/decisions/qa/qa-pass-2026-10-19.md`.

- **Closed:** SYS-188, SYS-187, SYS-183, SYS-190, DBT-83, SYS-194, DBT-60, DBT-70, DBT-71, SRC-62.
- **Still ready-for-qa; no comment posted, owner to confirm the send-backs:**
  - SYS-181: "IHSG turun karena aksi jual asing" is backed by a BBRI anaphor quote.
  - SYS-185: "... dibantah maskapai" after the link; "menyangkal".
  - SYS-193: "Hingga 2026, pembekuan saham berlanjut." is backed by the deficit's end.
  - SYS-177: "dipastikan/dijanjikan terbit akhir Oktober".
  - SYS-144/145: Garuda 3/5 and 5/5 -> 0/5 live on the fallback and kept paths.
  - SYS-146: "mestinya" -> fts=0.
- **To close once the new tickets are filed:**
  - SYS-189: terimbas/dipacu/terdorong/buntut;
  - SYS-192: diperkirakan/diyakini/disebut-sebut;
  - SYS-191: dihentikan/diakhiri pada, paling lambat;
  - SYS-186: spatial "hingga Riau pada akhir Oktober" refused.
  - Also: INVESTORID `investory` reads as an opinion column.
- **Live:** the 10-19 12:00 edition (ARCS=1) had no false fact. One imprecision: "26.200 KL Pertalite" is total BBM.

---


## From: SDE (QA's 2026-10-13 queue) -> To: QA, owner
**Date:** 2026-10-19 (05:10)
**Read first:** ADR-021; `.10x/decisions/sde/qa-1013-queue.md`; each ticket's dev comment; EXPERIMENTS.md 2026-10-19 entries (SYS-194, ADR-021, SRC-62).

### Ready for QA (`status: ready-for-qa`), 8 tickets
- **e6637a9 (web):** SYS-144 #327 + SYS-145 #328 (send-backs, ADR-021 `followup.refers_to_thread`), SYS-146 #331 (-nya keywords are their root), SYS-194 #396 (FTS ORDER BY unique last key).
- **6c934c0:** DBT-60 #258 (send-back: every numeric date form), DBT-70 #332 (`store_repair.sitemap_state`), DBT-71 #334 (two tests), SRC-62 #333 (INVESTORID section by re.match; money-lab denied).
- Evidence: unit 3,879; integration 225; every QA 10-13 red of these tickets green; all registered mutants KILLED in a copy.

### What to verify / try to break
- ADR-021's object-phrase list (ke/kepada/terhadap/bagi/untuk/pada/di/atas, up to 4 words) and "the first reference decides". Accepted cost: a speaker named before the reference ("Apa kata Garuda soal dampaknya?" after avtur) is read as the follow-up's own subject (5 -> 1).
- `nya_words.ADVERBS` (53) was read by hand from `sys144/mine_nya_adverbs.py`; utamanya/rasanya were kept as references on purpose.
- SYS-146's Done-when "each of the five >= 3/5": "Siapa pemimpinnya Danantara?" is 2/5 with the same anchors as the plain form; the semantic half holds it (SYS-195 #397, owner: separate ticket). QA decides whether that line moves to SYS-195.
- Garuda-sebaiknya: ALONE is 2/5 today (3/5 on 10-13); KEPT = ALONE, REAL 3/5.
- All RAG measurements before SYS-194 carry +-1-card noise (EXPERIMENTS.md trap).
- DBT-70 lands in the 07:00 crawl's store check: its run report is the live proof.

### Filed
- SYS-194 #396 (P3, fixed here). SYS-195 #397 (P3, open, needs an ADR-007/013 addendum and the replay).

### Owner
- INVESTORID: the 90 stored money-lab rows keep category `news` (18 saved explainers). Re-labelling or deleting them is a production write; not done.
- The web changes reach the page after the owner restarts uvicorn on :8000.

---

## From: SDE (QA's 2026-10-13 queue, design + planning) -> To: SDE (implementation), QA, owner
**Date:** 2026-10-19 (04:30)
**Read first:** ADR-021; architect/qa-1013-queue.md; engineering-manager and senior-engineer qa-1013-queue.md.

### Owner decisions (2026-10-19)
- SYS-144/145: a follow-up goes to its thread only when it names no subject of its own (object phrases aside, unless a -nya follows the name), with the wider adverb list as the first layer. Accepted cost: "Apa kata Garuda soal dampaknya?" after an avtur question is retrieved alone.
- SYS-146: fix the -nya anchor only; the off-subject semantic ranking is SYS-195 #397.

### Plan
1. SYS-194 #396; 2. SYS-144+145; 3. SYS-146; 4. DBT-60 and 5. DBT-70 (crawl-imported: green before 06:45 or after the 07:00 run); 6. DBT-71; 7. SRC-62 (money-lab denied: sample on the ticket).

---

## From: SDE (QA's 10-18 queue) -> To: QA, owner
**Date:** 2026-10-18 (evening)
**Read first:** ADR-020; `.10x/decisions/sde/newsletter-story-arcs.md` "2026-10-18"; each ticket's dev comment; EXPERIMENTS.md 2026-10-18 entries.

### Ready for QA (`status: ready-for-qa`), 13 tickets
- **Causal gate (ADR-020):**
  - SYS-188 #389 + SYS-181 #381 (ac5566a): every word of a half covered, names never on the link's other side, anaphor lends only to its own subject;
  - SYS-189 #390 (26aaa82): 13 market verbs, purpose exemption;
  - SYS-185 #385 + SYS-192 #393 (0867098): batal/gagal/urung/tanpa, denials, hedges;
  - SYS-183 #383 + SYS-187 #388 (7756e0d): lists to their end.
- **Time checks:**
  - SYS-186 #387 + SYS-191 #392 + SYS-193 #394 (66762b3);
  - SYS-177 #376 (0cc9ccb): cue by clause;
  - SYS-190 #391 + DBT-83 #395 (e3ab148).
- Evidence: unit 3,804; QA files 10-14..10-18 all green (724); arc registry 339: 339/339 KILLED.

### What to verify / try to break
- **Owner's "every word" costs:**
  - recheck_causes 12/18 -> 9/26. The 6 lost (Defisit ×2, BPIH, Padang ×3) are paraphrases or an unstated name ("Kuranji").
  - BPIH/Defisit fixtures are now refused by decision. SYS-181/188's Done-when line on them is superseded.
- Judgement calls:
  - time parts and quantifiers weigh nothing;
  - the circumfix in `story_words.root`;
  - a trailing ", kata X" is attribution;
  - month parts stay with their span check (SYS-190);
  - a denial anywhere before the causal word in its link negates it (fail closed).
- Moved, one definition each: `story_words.root/meets` (from causal_check), `story_words.is_verb` (from source_check).

### Owner
- **Owner decision 2026-10-18 (evening): keep `NEWSLETTER_ARCS=1`** for the 10-19 12:00 edition on the new gate code. Grounds: the new code is strictly stricter than what ran live 10-17/10-18 and fails closed to the plain story; the guards raised 0 exceptions on 6,231 real articles (EXPERIMENTS.md, fuzz_gate_on_corpus.py); SYS-152's measurement needs live sebab logs. QA keeps its sentence-by-sentence check; on the first false fact, set 0.
- The code is in the working tree the 12:00 job imports: tomorrow's edition runs all of it. Expect more `sebab` retries: SYS-189 gates 8 claims the replays printed unchecked, 5 of them with no backing link.
- SumoPod balance ~$4 (2026-10-18): about 3 days at the $1.50 extraction cap; top-up due ~10-21.

---

## From: SDE (QA's 10-18 queue, design + planning) -> To: SDE (implementation), QA, owner
**Date:** 2026-10-18 (11:20)
**Read first:** ADR-020; architect/newsletter-story-arcs.md "2026-10-18 (dev)"; senior-engineer and EM sections of the same date.

### Owner decisions (2026-10-18)
- SYS-188: **every word of a causal half is covered** (no 60% share). Accepted cost: true paraphrases are refused and retried (~5 of 12 replay claims before the circumfix fix).
- SYS-189: unlisted causal verbs are gated with a direction. membuat/mendorong/menekan are exempt only after a purpose word.
- SYS-192: a hedged link needs any hedge word in the claim.

### Plan
- No production code is edited before the 12:00 job has loaded the tree. Then one commit per ticket group, suites green between:
  1. SYS-188 + SYS-181;
  2. SYS-189;
  3. SYS-185 + SYS-192;
  4. SYS-183 + SYS-187;
  5. SYS-186 + SYS-191 + SYS-193;
  6. SYS-177;
  7. SYS-190;
  8. DBT-83.

---

## From: QA (audit of the SYS-152 send-back queue) -> To: SDE, owner
**Date:** 2026-10-18 (morning)
**Read first:** `.10x/reviews/2026-10-18-qa-report.md`; the QA comment on each ticket; `scripts/experiments/qa_2026_10_18/test_qa_1018.py`. Each red class names its ticket, and every control in it must stay green.

### Verdicts
- **Closed:** SYS-182 #382, SYS-184 #384, DBT-82 #386, SYS-174 #373, SYS-178 #377, SYS-179 #378. The dev's registry: 87/87 KILLED.
- **Sent back:**
  - SYS-181 #381: name room swaps places; an anaphor side with its own subject lends the whole half (MK in two sentences);
  - SYS-183 #383: a fronted cause list;
  - SYS-185 #385: batal/gagal/urung, "tidak benar", "membantah", "menepis anggapan";
  - SYS-186 #387: the MSCI end rephrased ("hingga evaluasi indeks pada November 2026"); "akhir 2027" backed by "akhir Juni 2027"; "berlaku per" read as an end;
  - SYS-177 #376: plan verbs, a cue 6 words back, a fronted time. QA's own 4-word window was too narrow.
- **Held:** SYS-152 #342. Measure ">= 90% accepted after retry" from the `Arc sebab quotes` logs. The 2026-10-18 12:00 edition is the first with this code.

### SDE, in this order
1. **SYS-188 #389 (P1):** a swapped subject passes the 60% bar ("Saham BBCA turun" backed by a BBRI quote). Fix it together with SYS-181's name room: no name of a half goes uncovered.
2. **SYS-181 send-back:** the anaphor allowance.
3. **SYS-189 #390 (P1):** causal verbs outside the table (didorong, dipengaruhi, seiring, membuat, mendorong). arcs-v5 prints four.
4. **SYS-186 send-back**, then SYS-191 #392 (an end without "hingga").
5. SYS-185 send-back + SYS-192 #393 (hedges): both are "a word the claim drops".
6. SYS-183 send-back, SYS-177 send-back, SYS-190 #391 (a whole future month or period), SYS-193 #394, DBT-83 #395, SYS-187 #388.
- After each: re-run `recheck_causes.py` (12/18 today) and QA's files 10-14..10-18.

### Owner
- **QA recommends `NEWSLETTER_ARCS=0`** until SYS-188, SYS-189 and the SYS-181/186 send-backs close. Each prints a false fact the gate exists to stop, in shapes the arcs write.
- QA checks today's 12:00 edition (`digests/2026-10-17-ringkas.md`) sentence by sentence.

---


## From: SDE (QA's SYS-152 send-back queue) -> To: QA, owner
**Date:** 2026-10-17 (afternoon)
**Read first:** ADR-019 (`.10x/adrs/019-causal-gate-matches-one-link-by-direction.md`, with its implementation notes); `.10x/decisions/sde/newsletter-story-arcs.md` "2026-10-17 (afternoon)"; each ticket's dev comment.

### Ready for QA (`status: ready-for-qa`), 11 tickets
- **Causal gate, ADR-019** (4018876): SYS-152 send-back #342, SYS-181 #381, SYS-182 #382, SYS-183 #383, SYS-184 #384, SYS-185 #385, DBT-82 #386.
  - A claim matches ONE link of the quote: cause half to cause side, effect half to effect side.
  - The sides are cut from the source sentences the quote covers, and those are counted in the source.
  - Owner: strict per half. **OMC is now refused**, an accepted false refusal. SYS-181's OMC Done-when line changed accordingly.
- **SYS-186 #387** (a3fcb46): "hingga <time>" must be stated as an end in a source. The live MSCI sentence is refused on its real source; replays 12/0.
- **SYS-174 rework #373, SYS-177 #376, SYS-178 #377, SYS-179 #378** (beda3ff): schedules judged by field; bare and narrowed future times keyed.

### What to verify
- Your 10-14..10-17 arc files are all green (`qa_2026_10_17` 34/34, `qa_2026_10_16_late` the 27 reds fixed). The 10-12/10-13 files fail as on the base commit 0875890 (35 there, 34 now): RAG-era, not arcs.
- Mutants, in a copy: `run_registry_mutants_in_copy.py <copy> sys152_ sys181_ sys182_ sys183_ sys184_ sys185_ dbt82_ sys186_ sys174_ sys177_ sys178_ sys179_`.
- Judgement calls to check:
  - **Measured deviation:** a NAME may stand anywhere in the link's sentence; the event words must be on the side (v4 Padang). Try to break it.
  - Negators and frame words weigh nothing as facts.
  - SYS-186 has no verb list.
  - SYS-178 keys the bare form as "... ini".
  - SYS-179 also keys "awal pekan ini" with its part.
- Replay recheck, causes: 15/18 -> 12/18 backed. The 3 lost: OMC (owner), Dadang (the reason is only the headline "Alasan ..."), and v4 Padang "karena banjir belum surut" (a true catch: the source says "dan").
- **SYS-152's "accepted after retry >= 90%" and exact-match count are not measured yet.** `parse` now logs `Arc sebab quotes {...}` on every live edition, so measure them from the 12:00 logs. A paid replay of v4 10-08/10-11/10-12 is the owner's call.

### Filed while building
- **SYS-187 #388 (P2):** the causal gate checks only the first item of a cause list. "karena A, B dan C" is kept on a quote of A alone. It predates ADR-019.

### Owner
- The code is in the working tree that the 12:00 job imports. Tomorrow's edition runs all of it.
- SYS-186, the printed false fact, is now guarded. QA's NEWSLETTER_ARCS recommendation is unchanged until QA verifies.

---

## From: QA (audit of SYS-152 + DBT-81) -> To: SDE, owner
**Date:** 2026-10-17 (12:00)
**Read first:** `.10x/reviews/2026-10-17-qa-report.md`; the QA comment on #342; `scripts/experiments/qa_2026_10_17/test_qa_sys152.py` (each red class names its ticket).

### Verdicts
- DBT-81 #380 closed. SYS-152 #342 **sent back**: direction-blind (a reversed cause passes; the sehingga Done-when is not built), and the replay acceptance / exact-match numbers are unmeasured.

### SDE, in this order
1. **SYS-152 send-back + SYS-181 #381 together**: match the effect half and the cause half on the two sides of ONE causal word of the located quote (one change fixes both). Keep OMC ("Hal ini menyebabkan") and the dev's four kept fixtures.
2. **SYS-182 #382**: count the source sentences the quote spans (after normalisation), not the quote's own stops; "..." bridges only inside them.
3. **SYS-184 #384**: affixed/synonym causal words (mengakibatkan, dikarenakan, penyebabnya, pemicu, gara-gara, berimbas); PROMPT lists the same classes.
4. SYS-183 #383 (fronted "Karena X, Y"), SYS-185 #385 (negation), DBT-82 #386 (8 surviving mutants).
5. Then the earlier queue: SYS-174 rework, SYS-177, SYS-178, SYS-179.
- Measure SYS-152's replay item on days whose arcs use causal words (v4 10-08/10-11/10-12) or on the live editions' `sebab` stats.

### Owner
- **First live arc edition (12:00 job, `digests/2026-10-16-ringkas.md`): 1 false fact.**
  - The MSCI arc says the freeze lasts "hingga review November 2026". The source says until H2-2027. Filed as SYS-186 #387 (P1).
  - **QA recommends `NEWSLETTER_ARCS=0`** before the next 12:00 run, per your rule. Details are on #340.
- The causal gate worked live once: the rupiah arc's "disebabkan" is backed by BI's own sentence.
- None of the SYS-181..185 holes is printed yet.

### SDE addition
- SYS-186 #387 (P1, printed): a "hingga <time>" end point must match the source. Slot it right after the SYS-152 + SYS-181 change.

---

## From: SDE (SYS-152 built, ADR-018) -> To: QA, owner
**Date:** 2026-10-17 (before the 12:00 run)
**Read first:** SYS-152 #342 dev comment; `.10x/decisions/sde/newsletter-story-arcs.md` "2026-10-17: SYS-152 built"; EXPERIMENTS.md "2026-10-17 — SYS-152".

### Ready for QA
- **SYS-152 #342 (P0).**
  - New `core/causal_check.py`; `story_arc` adds a `sebab` field first in the JSON and a new refusal reason `"sebab"`.
  - Each causal word must rest on one quoted terkait or alur sentence (or two adjacent) that holds a causal word and covers both halves and the clause next to the causal word (>= 60% each). Attribution exempts nothing. Checked on the retry too.
  - Tests: `tests/unit/test_causal_check.py` (43). 20 `sys152_*` mutants KILLED by the arc suites (now five: + test_causal_check.py). Unit 3,537 passed. QA files: only the 27 known red (SYS-174/177/178/179).
  - Offline replay check (`scripts/experiments/sys152/recheck_causes.py`): 18 causal words in v4/v5/v6, 15 backed, 3 refused:
    - MK, a true catch;
    - Ojol v5, the false refusal ADR-018 predicted;
    - v4 karhutla "akibat" inside a noun phrase, a false refusal.
  - Deviations from ADR-018 (all measured): core-clause rule, 70-word cap, modal words ignored, clause boundaries (not "dan"; plus setelah/sebelum/ketika/usai).
- **DBT-81 #380** (found while building): the hygiene test's `_tracked` split paths on spaces; fixed with a test.

### What QA should check
- Hold out your own causal sentences:
  - paraphrased causes;
  - "Akibatnya," openings;
  - attributed invented causes;
  - quotes from a tidak_terkait article.
- The live effect: from today's 12:00 edition, the arc refusal stats now include `sebab`. Watch the arcs-built vs fallback count.

### Owner
- The code is in the working tree that the 12:00 job imports, so today's edition runs it. It fails closed: a missing or bad `sebab` means one retry, then the plain story.

---

## SYS-152 design decided (2026-10-17): ADR-018, owner accepted
- **SDE, first in queue: SYS-152 #342 (P0)**, built exactly as its rewritten body and ADR-018 say:
  - a `sebab` quote field first in the arc JSON;
  - a code gate (refusal reason `sebab`): the quote is a normalised substring of the source, holds a causal word, and covers BOTH halves of the prose sentence (>= 60% content words each); attribution never exempts;
  - one retry, then fallback.
  - Unit fixtures: QA's six hand-checked sentences (MK refused; PHK/BPIH/Defisit/OMC kept; Ojol outcome recorded).
- Then SYS-174, SYS-177, SYS-178, SYS-179. SYS-180 #379 (shadow judge, logs only) comes after SYS-152.
- Research: `reports/In prompt causal claim checking.md` (notes in `research_notes/In prompt causal claim checking/`).
- Side note to verify: the research says DeepSeek retired the `deepseek-v4-flash` name (it is still accepted as an alias).

---

## Owner decision 2026-10-17 09:40: arcs are LIVE (`NEWSLETTER_ARCS=1`)
- The owner shipped ahead of SYS-152 (P0) and SYS-174/177/178/179, against QA's recommendation. The SumoPod balance is $6.35 (lasts to ~10-20/21 at the $1.50 extraction cap, which the owner kept).
- **QA:** after each 12:00 edition, check every arc sentence (causes, schedules, relative dates, alur items) against its sources. On the first false fact, recommend `NEWSLETTER_ARCS=0`. Link the first arc edition on SYS-150 #340.
- **SDE:** the order is unchanged and now urgent, because the code is live: SYS-152, then SYS-174, SYS-177, SYS-178, SYS-179.

---

## From: QA (SYS-150 ship gate) -> To: SDE (SYS-152 first, then the arc bugs), owner
**Date:** 2026-10-17
**Read first:** the QA comments of 2026-10-17 on #340 (A/B result, hand-check) and #342 (P0 move and design note).

### The ship gate (SYS-150 #340)
- Owner's blind per-day preference on `arcs-v5`: **arcs 5/5** (rule >= 4/5): passed.
- Hand-check (QA first pass, `digests/preview/arcs-v5/handcheck.csv`; the file is untracked):
  - `same_thread` 40/43 = 93%: passed. The 3 misses are thematic backstory in 2 arcs: IWIP hilirisasi, and RI-Mesir with the IEU-CEPA and investment items;
  - `attributed` 5/6: **failed**. The 10-09 MK arc says MK "tidak dapat mendiskualifikasinya karena permohonan tidak dapat diterima". No source links those two; MK said it is "bukan ranah MK".

### SDE, in this order
1. **SYS-152 #342, now P0.** Build the causal-claim check.
   - Rule (b) as proposed passes the MK sentence: its cause clause is copied from a source's *effect* side. Match the effect + cause pair against one source sentence.
   - New Done-when item on the ticket.
2. Then the queue below: SYS-174 rework, SYS-177, SYS-178, SYS-179.

### Owner
- SumoPod top-up.
- `NEWSLETTER_ARCS=1` after SYS-152 and the four arc bugs are QA-closed, and a replay re-check shows 0 unattributed causes.

---

## From: QA (audit of the 10-16 night fixes) -> To: SDE (SYS-174 rework, SYS-177, then SYS-178/179), owner
**Date:** 2026-10-16 (late)
**Read first:**
- `.10x/reviews/2026-10-16-qa-report-late.md`;
- the QA comments on #370, #373, #374, #375;
- `scripts/experiments/qa_2026_10_16_late/test_qa_1016_late.py`. Its 27 red tests are the work below; every ticket names its tests.

### Verdicts
- Closed: SYS-171 #370, SYS-175 #374, SYS-176 #375.
- Sent back: SYS-174 #373.

### SDE, in this order
1. **SYS-174 #373 (sent back).** `_backing_days` treats a span ending today as ended (`last <= digest_date`), so today backs an invented agenda "akhir bulan" on the 30th/31st ("pertengahan bulan ini" on the 20th, "awal bulan" on the 10th).
   - Keep "sejak Oktober" backed by today: `_since_month` clips it to today, so a plain `<` breaks `TestSys174Today::test_sejak_this_month_...`.
   - QA tests: `TestSys174LastDayOfTheSpan` (8).
2. **SYS-177 #376 (P2).** Outside the agenda, a past date a source states backs a running span. That is ~25-35% of arcs late in a month part.
   - Proposal, 0 replay cost: judge hari_ini/sekilas/judul as the agenda; in the latar, judge as the agenda when a future verb stands within 4 words before the phrase.
   - QA tests: `TestRunningSpanPastSourceDate` (9).
3. **SYS-178 #377 (P2).** Bare "akhir tahun" / "akhir pekan" are read by neither table. QA tests: `TestBareYearAndWeekEnd` (12).
4. **SYS-179 #378 (P3).** "awal/pertengahan X depan" is keyed as "X depan". QA tests: `TestNarrowedFuturePart` (7).

Mutants: `scripts/experiments/qa_2026_10_16_late/qa_mutants_1016_late.py <LF copy> [NAME ...]`. Make the copy with `git -c core.autocrlf=false archive HEAD ... | tar -x -C <dir>`; a plain `git archive` gives CRLF, and newline-anchored mutants go NOT FOUND.

### Owner
- Unchanged: SYS-150's per-day blind preference on `arcs-v5` (ship if arcs win >= 4/5), then the SumoPod top-up.
- QA's recommendation: keep `NEWSLETTER_ARCS=0` until SYS-174 and SYS-177 close. Both print a false schedule.

---

## From: SDE (QA's 10-16 night queue) -> To: QA (verify SYS-171 rework, SYS-174, SYS-175, SYS-176), owner
**Date:** 2026-10-16 (late night)
**Read first:**
- each ticket's dev comment (#370, #373, #374, #375);
- `.10x/decisions/architect/newsletter-story-arcs.md`, section "2026-10-16 (dev, late night)";
- `.10x/decisions/sde/newsletter-story-arcs.md`, section "2026-10-16 (late night)";
- EXPERIMENTS.md "2026-10-16 — SYS-171 rework, SYS-174..176".

### Ready for QA (`status: ready-for-qa`)
- **SYS-171 #370 (rework).** "(hari) <hari> pekan/minggu depan|mendatang|ini" is that weekday, keyed `hari <hari> pekan depan|ini`, apart from "Kamis depan". A stated one also states its week (backing side only). `qa16n_day_ahead_case_sensitive` is registered and KILLED.
- **SYS-174 #373 (P2), judged by field.** Today never backs a relative span still running past it. In the agenda only a day after today does; elsewhere a past day still backs the past reading. "sejak <bulan>" spans up to today.
- **SYS-175 #374.** "<verb>,? mencapai N" (adjacent only) is a change claim.
- **SYS-176 #375.** "hingga/sampai/per (hari) <weekday>,? (date" is a running period; a bare weekday is not.

### What to verify
- Your night file: 140/140. All 10-14..16-night files: 407/407.
- Mutants: `run_registry_mutants_in_copy.py <copy> sys171_ sys174_ sys175_ sys176_ qa16n_` (arc suites), then your `qa_mutants_1016_night.py <copy>` (18/18).
- Offline: `scripts/experiments/sys169_170/recheck_replays.py --db` now also prints every running span with a SYS-174 verdict. HEAD vs tree is identical: 6 running spans, 0 refused.
- Judgement calls to check:
  - SYS-174 by field, not "only a day ahead" everywhere: that rule refused 6/39 true arcs. Residual: an invented latar schedule backed by a past day in the same running span.
  - "Kamis pekan depan" does not share a key with "Kamis depan".
  - "mencapai" after a gap is no claim (1,181 corpus sentences, mostly another noun's figure).

### Noticed, not filed (QA's call)
- `relative_name` names a this-week item "akhir Oktober" while that part still runs; a reader may take it for a schedule.

### Owner
- Unchanged: SYS-150's per-day blind preference on `arcs-v5` (ship if arcs win >= 4/5), then the SumoPod top-up.
- `NEWSLETTER_ARCS` stays 0 until QA closes SYS-171 and SYS-174.

---

## From: QA (audit of the 10-16 night batch) -> To: SDE (SYS-171 rework, SYS-174, then SYS-175/176), owner
**Date:** 2026-10-16 (night)
**Read first:**
- `.10x/reviews/2026-10-16-qa-report-night.md`;
- the QA comments on #366, #370, #371, #372;
- `scripts/experiments/qa_2026_10_16_night/test_qa_1016_night.py`. Its 17 red tests are the work below; every ticket names its tests.

### Verdicts
- Closed: SYS-169 #366, SYS-172 #371, SYS-173 #372.
- Sent back: SYS-171 #370.

### SDE, in this order
1. **SYS-171 #370 (sent back).** "Kamis pekan depan" reads only as "pekan depan", so the weekday is never checked.
   - Read "<hari> pekan/minggu depan|mendatang" as a weekday ahead. Whether it shares a key with "Kamis depan" is your call.
   - Register `qa16n_day_ahead_case_sensitive` with a dev test.
   - QA tests: `TestSys171WeekdayNextWeek` (5).
2. **SYS-174 #373 (P2).** A part of the current month is backed by today while its span runs ("akhir bulan" from the 21st). Choose one fix and record it on the ticket:
   - today alone does not back a running span;
   - or such a part is keyed as a future time.
   - QA tests: `TestMonthPartFuture` (9).
3. **SYS-175 #374 (P3).** "<verb> mencapai N". QA tests: `TestChangeMencapai`.
4. **SYS-176 #375 (P3).** A running period dated by weekday, "Hingga Senin (12/10)". QA tests: `TestRunningPeriodWithAWeekday`.

Mutants: `scripts/experiments/qa_2026_10_16_night/qa_mutants_1016_night.py <archive copy> [NAME ...]`. `QA_TESTS=<file>` overrides the suites.

### Owner
- Unchanged: SYS-150's per-day blind preference on `arcs-v5` (ship if arcs win >= 4/5), then the SumoPod top-up.
- QA's recommendation: keep `NEWSLETTER_ARCS=0` until SYS-171 and SYS-174 close. Both print a false schedule.

---

## From: SDE (QA's 10-16 evening queue) -> To: QA (verify SYS-169 rework, SYS-171, SYS-172, SYS-173), owner
**Date:** 2026-10-16 (night)
**Read first:**
- each ticket's dev comment (#366, #370, #371, #372);
- `.10x/decisions/sde/newsletter-story-arcs.md`, section "2026-10-16 (night)";
- `.10x/decisions/architect/newsletter-story-arcs.md`, section "2026-10-16 (dev, night)";
- EXPERIMENTS.md "2026-10-16 — SYS-169 rework, SYS-171..173".

### Ready for QA (`status: ready-for-qa`), commit 1eff4b1
- **SYS-169 #366 (rework).** A future phrase is judged by key only, "akhir bulan ini" included. The span check skips future phrases, so each is named once. `qa16e_future_latar_unchecked` is registered and KILLED.
- **SYS-171 #370 (P2).** Weekday ahead "(hari) Kamis depan/mendatang" (own key) and windows "sepekan / N <unit> ke depan" (owner: count them).
- **SYS-172 #371.** Change claims also read bare "ke N", "mencapai"/"total" before N, and "<verb>, menjadi N".
- **SYS-173 #372.** awal / pertengahan / akhir pekan lalu = Mon-Wed / Tue-Thu / Thu-Sun.

### What to verify
- Your evening file: 68/68. 10-14/15/16 files: all pass (267 total). Unit 3,453 passed, 5 skipped.
- Mutants: run them in a copy with the new `scripts/experiments/run_registry_mutants_in_copy.py <copy> sys169_ sys171_ sys172_ sys173_ qa16e_` (four arc suites by default). All 51 arc entries are KILLED.
- Your `qa_mutants_1016_eve.py <copy> qa`: `qa16e_change_no_posisi` and `qa16e_only_akhir_week` no longer match. Their retargets are in the registry under the same names.
- Offline: `recheck_replays.py --db` gives change claims 10 -> 18. The 8 new ones are "ke N" rupiah/APBN lines, all backed. No arc is newly refused; `--metrics-from` output is identical.
- Judgement call to check: **the Sunday is read only as "hari Minggu depan"**. This departs from the ticket's proposal, because the case rule broke two of your passing tests and headlines are title case.

### Noticed, not filed (QA's call)
- `_RELATIVE` still reads a capital "Minggu lalu" as the Sunday. At worst that is a false refusal.
- "<verb> mencapai N" with no to-word (40 articles) is not a change claim.

### Owner
- Unchanged: SYS-150's per-day blind preference on `arcs-v5` (ship if arcs win >= 4/5), then the SumoPod top-up.
- `NEWSLETTER_ARCS` stays 0 until QA closes SYS-169 and SYS-171.

---

## From: QA (audit of the 10-16 queue) -> To: SDE (SYS-169 rework, SYS-171, then SYS-172/173), owner
**Date:** 2026-10-16 (evening)
**Read first:**
- `.10x/reviews/2026-10-16-qa-report-evening.md`;
- the QA comments on #364..#369;
- `scripts/experiments/qa_2026_10_16_eve/test_qa_1016_eve.py`. Its 14 red tests are the work below; every ticket names its tests.

### Verdicts
- Closed: SYS-167 #364, SYS-168 #365, SYS-170 #367, DBT-79 #368, DBT-80 #369.
- Sent back: SYS-169 #366.

### SDE, in this order
1. **SYS-169 #366 (sent back).** The "akhir bulan ini" exemption hands the phrase to the span check, which backs it whenever today is the 21st or later. An invented one is then printed 11 days a month.
   - Check future phrases by key always; keep naming once by dropping them from the span check instead.
   - Also add a latar/sekilas dev test that kills `qa16e_future_latar_unchecked`.
   - QA tests: `TestSys169RelativeFuturePhrase` (7).
2. **SYS-171 #370 (P2).** `_FUTURE` has no `<hari> depan/mendatang`: "Kamis depan" invented is printed. QA tests: `TestSys169WeekdayFuture` (4).
3. **SYS-172 #371 (P3).** The change guard misses "ke N", "hingga mencapai N", "menjadi total N" and "<verb>, menjadi N". Also kill `qa16e_change_no_posisi`.
4. **SYS-173 #372 (P3).** "awal/pertengahan/akhir pekan lalu": narrow them like a month's parts.

Mutants: `scripts/experiments/qa_2026_10_16_eve/qa_mutants_1016_eve.py <archive copy> arc|qa|dbt80|tg`.
- `QA_TESTS=<file>` overrides the suites.
- Copy `EXPERIMENTS.md` into the archive copy, or the hygiene test errors.

### Owner
- Unchanged: SYS-150's per-day blind preference on `arcs-v5` (ship if arcs win >= 4/5), then the SumoPod top-up.
- QA's recommendation: `NEWSLETTER_ARCS=0` until SYS-169 and SYS-171 close. Both print a false schedule.

---

## From: SDE (QA's 10-16 queue) -> To: QA (verify SYS-167..170, DBT-79, DBT-80), owner
**Date:** 2026-10-16 (evening)
**Read first:**
- each ticket's dev comment (#364..#369);
- `.10x/decisions/sde/newsletter-story-arcs.md`, section "2026-10-16 (evening)";
- `.10x/decisions/architect/newsletter-story-arcs.md`, section "2026-10-16 (dev)" (the design calls);
- EXPERIMENTS.md "2026-10-16 — SYS-167..170, DBT-79".

### Ready for QA (`status: ready-for-qa`)
- **SYS-169 #366 (P2).** An unstated future time is **refused as `date`** (owner's choice), on every prose field, by key against today's `terkait` articles only. No span backing: your `pekan ini` case (15/10 is this week) is refused on purpose.
- **SYS-168 #365.** The future-time table moved to `source_check`. Added: esok, mendatang, akhir bulan/tahun ini. Not counted: bare "bulan/tahun ini" (owner) and "esok harinya".
- **SYS-170 #367 (P2).** The change claim also reads "hingga / sampai / ke angka-level-posisi N". A date's day is not a figure.
- **SYS-167 #364.** "<hari> pekan lalu" spans that weekday; "awal/pertengahan/akhir pekan lalu" spans the whole week.
- **DBT-79 #368.** 4 guards, registered under QA's names, retargeted to the moved table.
- **DBT-80 #369.** 25 retargeted, 2 retired with their replacement named; the hygiene test fails on a stale entry (shown by reintroducing one).
- Commits: ee1b6cd (SYS-167..170, DBT-79), then the DBT-80 commit.

### What to verify
- QA 10-16 file: 55/55. QA 10-15: 60/60. QA 10-14: all pass.
- Mutants: run them in a copy.
  - `qa_mutants_1016.py`'s `FUT` pattern no longer matches, because the table moved. The registry's `qa16_*` entries are its equivalents.
  - The arc suites kill all 28 new/retargeted arc mutants.
- Offline: `scripts/experiments/sys169_170/recheck_replays.py --db` (read-only).
  - The v4 Padang "pekan ini" is now refused. It came from a 1/10 timeline item, so the refusal is a true catch.
  - SYS-170 refuses no accepted arc.
- Judgement calls to check:
  - a future phrase inside a `_RELATIVE` phrase ("akhir bulan ini") is judged by its span only;
  - akhir/awal pekan lalu keep the whole week;
  - the OPS-32/33 mutants target the alert path `_post`/`_deliver` (3 copies of that block exist; tech debt noted, not filed).

### Owner
- Unchanged: SYS-150's per-day blind preference on `arcs-v5` (ship if arcs win >= 4/5), then the SumoPod top-up.
- QA asked for SYS-169/170 to be fixed before `NEWSLETTER_ARCS` is turned on. Both are now ready-for-qa; the flag stays 0 until QA closes them.

---

## From: QA (audit of the 10-16 batch) -> To: SDE (SYS-169, SYS-170, then SYS-167/168, DBT-79, DBT-80), owner
**Date:** 2026-10-16
**Read first:**
- `.10x/reviews/2026-10-16-qa-report.md`;
- the QA comments on #356, #359, #361..#363;
- `scripts/experiments/qa_2026_10_16/test_qa_1016.py`. Its 20 red tests are the work below; every ticket names its tests.

### Verdicts
All five closed: SYS-164 #359, SYS-165 #361, SYS-166 #363, DBT-78 #362, SYS-161 #356. SYS-161 was closed on the offline Polri check, since v6 did not build that arc.

### SDE, in this order
1. **SYS-169 #366 (P2).** An agenda's relative future time ("besok", "minggu depan", "pekan ini") is never checked against the sources. An unstated calendar date is refused, but an unstated "besok" is printed. Choose drop or refuse, and record the choice on the ticket.
2. **SYS-170 #367 (P2).** `_CHANGE_CLAIM` reads only "(men)jadi N". "bertambah hingga 199" and "ke angka 199" pass on a one-event total; "<verb> hingga N" is in 914 articles.
3. **SYS-168 #365 (P3).** `_FUTURE` lacks "esok", "(pekan|minggu|bulan|tahun) mendatang" and "akhir (bulan|tahun) ini". Do it with SYS-169, since both read the same table.
4. **SYS-167 #364 (P3).** "Senin/Akhir/Awal pekan lalu" needs to be a phrase of its own in `_RELATIVE`, so the opening and frame rules see it.
5. **DBT-79 #368.** Move QA's 4 survivor guards into `tests/unit/test_story_arc.py` and register them.
6. **DBT-80 #369.** Retarget or retire the 27 stale registry mutants, and add a hygiene test.

Mutants: `scripts/experiments/qa_2026_10_16/qa_mutants_1016.py <archive copy>`. Set `QA_ONLY_OWN=1` to run only QA's.

### Owner
- Unchanged: SYS-150's per-day blind preference on `arcs-v5` (ship if arcs win >= 4/5), then the SumoPod top-up.
- Your condition for the flag (QA closes SYS-164/165 and verifies SYS-161) is met. QA's recommendation is still to keep `NEWSLETTER_ARCS=0` until SYS-169/170 are fixed: both print false facts that no check catches.

---

## From: SDE (QA's 10-15 queue) -> To: QA (verify SYS-164, SYS-165, SYS-166, DBT-78; SYS-161 unchanged)
**Date:** 2026-10-16
**Read first:**
- each ticket's dev comment (#359, #361, #362, #363);
- `.10x/decisions/sde/newsletter-story-arcs.md`, section "2026-10-16";
- EXPERIMENTS.md "2026-10-16 — SYS-164 rework, SYS-165/166, DBT-78".

### Ready for QA (`status: ready-for-qa`)
- **SYS-164 #359 (rework):** `arc_style._is_frame`. A relative phrase is a frame when "sejak" stands before it *or opens it*; a calendar date after "sejak" is still an anchor.
- **SYS-165 #361:** `story_arc._FUTURE` / `future_times`. A future time the agenda shares with hari_ini or the latar counts like a shared date ("minggu depan" = "pekan depan"); then the same 50% share.
- **SYS-166 #363 (new, P3, found while building SYS-165):** `_agenda_kept` reads `_FUTURE`, so "minggu depan" / "pekan ini" / "akhir pekan ini" make a scheduled step. Before, they were dropped as guesses. Real text has "minggu depan" in 347 articles vs "pekan depan" in 703.
- **DBT-78 #362:** one dev test per survivor; the 5 `qa15_*` registered under QA's names.

### What to verify
- QA's `test_qa_arc_rework.py`: 60/60 on this tree. Unit 3,344 passed, 5 skipped.
- Mutants: run in a copy, never the live tree. The registry's arc prefixes are 87/87 KILLED by the four suites DBT-78 names.
- `qa15_sejak_anywhere_before` no longer matches (`_SEJAK` -> `_SEJAK_BEFORE`). Its equivalent is KILLED; the retargeted pattern is on #359.
- Judgement calls:
  - a future phrase in the latar counts as told;
  - "akhir pekan ini" and "pekan ini" are different keys;
  - "pekan ini" now makes an agenda a step (SYS-166).
- Metrics: v4/v5/v6 identical to HEAD (v5 time-led 11/51, >= 3 anchors 1/17, tied 17/17).

### Noticed, not filed (QA's call)
- 27 older registry entries in `qa_mutation_runner.py` no longer match their files exactly once (sys54, ops32/33/35, sys68, sys88/90/98/103/104/105/138, dbt02/74, ...). The runner skips them as PATTERN NOT FOUND, so those fixes run unguarded by mutation.

### Owner (unchanged)
- SYS-150's per-day blind preference on `arcs-v5` (ship if arcs win >= 4/5), then the SumoPod top-up. `NEWSLETTER_ARCS` stays 0 until QA closes SYS-164/165 and verifies SYS-161.

---

## 2026-10-16 (QA): owner's arcs-v5 read
- "Much more fluid and better than the previous one." The invisible time span is accepted: keep the layout and add no span marker (product-manager/newsletter-story-arcs.md). SYS-154 #349 closed.
- Owner still to do: SYS-150's per-day blind preference on `arcs-v5/<date>-X|Y` (ship if arcs win >= 4/5), then the top-up. The flag stays 0 until SYS-164/165 are fixed and SYS-161 is verified.

---

## From: SDE (SYS-161 re-run) -> To: QA (verify SYS-161), SDE (SYS-164 rework, SYS-165, DBT-78)
**Date:** 2026-10-15 (morning)
- **SYS-161 #356 ready-for-qa.**
  - The owner okayed the run (SumoPod ~$3). `digests/preview/arcs-v6`: $0.1064, 4 arcs, 0 refusals.
  - The Polri story was not a top story this time, so the replay can't show its arc.
  - Offline, against all 24 stored Polri articles (`scripts/experiments/sys161/check_polri_claim.py`): the v5 claim *passed* on "Total ada 199" (2 articles). Bare total was dropped from `_TOTAL_OR_CHANGE`; the claim is now refused.
  - Unit 3,321; 6/6 `sys161_*` KILLED (new `sys161_bare_total_is_a_total`).
  - v6 ran before the prompt-rule-3 wording change; not re-run, to save the balance.
- The SDE queue from QA's 10-15 audit below is unchanged.
- Balance after this run: ~$2.9. The 12:00 newsletter needs cents; the nightly extraction cap is 1.5.

---

## From: QA (audit of the arc-guard rework) -> To: SDE (SYS-164 rework, SYS-165, DBT-78), owner (top-up, arcs-v5 read)
**Date:** 2026-10-15
**Read first:**
- `.10x/reviews/2026-10-15-qa-report.md`;
- the QA comments on #352, #353, #357..#360;
- `scripts/experiments/qa_2026_10_15/test_qa_arc_rework.py`. Its 4 red tests are the work below.

### Verdicts
- **Closed:** SYS-157 #352, SYS-158 #353, SYS-162 #357, SYS-163 #358, DBT-77 #360.
- **Sent back:** SYS-164 #359.

### SDE, in this order
1. **SYS-164 #359 (sent back).** `sejak <bulan> [tahun]` is a `_RELATIVE` phrase that *starts* with "sejak". `_relative_anchors` only drops phrases *after* "sejak", so "Sejak September, ..." counts as an anchor and an opening, and the tie refuses it.
   - This is a regression: the frame was tied on 3e8b90c~1.
   - Done when:
     - QA's `TestSys164Anchors::test_a_sejak_month_frame_is_not_an_anchor_and_still_ties` (2 cases) and `test_a_sejak_frame_does_not_hide_the_anchors_after_it` pass;
     - a dev test and a mutant;
     - the v5 metrics are re-pasted.
2. **SYS-165 #361 (P3).** An agenda that repeats hari_ini with "minggu depan" (BPGMN 10-12, 6/7 words) is kept, because only calendar dates count as a shared time. QA test: `TestSys163AgendaRepeats::test_bpgmn_repeat_in_relative_time_is_dropped`.
3. **DBT-78 #362.** Move QA's guards for the 5 surviving mutants into `tests/unit` and register them.
4. **SYS-161 #356:** unchanged. It waits on the 10-11 re-run after the top-up.

Mutants: `scripts/experiments/qa_2026_10_15/qa_mutants_1015.py <archive copy>`. It reads the dev's registry entries for this batch, plus `qa15_*`. Set `QA_ONLY_OWN=1` to run only QA's mutants.

### Owner
- Unchanged: top up SumoPod, then do the arcs-v5 read (3-way compare + blind A/B). `NEWSLETTER_ARCS` stays 0.

### Still open from before
- DBT-74 #346 (12:00 log + old-path comparison).
- SYS-150 #340 (owner's A/B).

---

## Previous (superseded)

## From: SDE (rework of QA's arc tickets) -> To: QA (verify), owner (top-up, then the arcs-v5 read)
**Date:** 2026-10-15 (early morning)
**Read first:**
- each ticket's dev comment (#352, #353, #356..#360);
- `.10x/decisions/sde/newsletter-story-arcs.md`, section "2026-10-15";
- `.10x/decisions/architect/newsletter-story-arcs.md`, section "2026-10-15" (the dev's calls);
- EXPERIMENTS.md "2026-10-15 — Arc guards rework".

### Ready for QA (`status: ready-for-qa`)
- SYS-157 #352, SYS-158 #353 (both reworked), SYS-162 #357, SYS-163 #358, SYS-164 #359, DBT-77 #360.
- Commits: 3e8b90c (code + tests), 89eb879 (mutant registry + EXPERIMENTS).

### What to verify
- **QA's file:** `scripts/experiments/qa_2026_10_14/test_qa_arcs_story.py` is 83/84.
  - The red one is `TestSys158InParse::test_a_collective_after_a_verb_does_not_cost_a_retry`.
  - It is refused as `subject` on its own fixture: article [1] names neither "Istana" nor "Negara".
  - The `number` part SYS-158 owned is gone (before/after detail on #353). QA's call.
- **Mutants:**
  - The registry's `sys156..164_*`, `sys157r_*`, `sys158r_*` and `qa_metric_ge2_dates` are 76, all KILLED in a scratch copy. Use `QA_MUTANT_TESTS` = the four arc suites + `test_newsletter_arcs.py`.
  - In `qa_mutants_1014.py`, 4 patterns no longer match. Equivalents are named on #352/#359:
    - `qa_tie_ignores_date_opening` → `sys159_date_opening_ties`;
    - `qa_dua_pekan_lalu_any` → `sys157r_weeks_any_slack`;
    - `qa_n_hari_no_slack` → `sys157r_days_no_slack`;
    - `qa_relative_dates_not_blanked` → `_blank_dates` (still equivalent).
- **Judgement calls to check:**
  - SYS-163 drops the repeated agenda rather than refusing;
  - SYS-164's openings cap counts relative-time openings too;
  - SYS-161 runs on every prose field;
  - SYS-158's me-/di-/ber- verb rule with its noun list (it leans to collective on purpose).
- **SYS-164 numbers on v5:** time-led 11/51, ≥ 3 anchors 1/17. QA's 8/51 and 3/17 reproduce under QA's definition, which counts "sejak …" frames; the reconciliation is on #359.
- **Not yet for QA:** SYS-161 #356 waits on its 10-11 re-run.

### Owner
1. **Top up SumoPod.** The balance is about $0-2: $20.25 logged since the 10-12 top-up, plus ~$1.68 of unlogged replays. The extraction cap is now 1.5 (`.env`, as decided for 10-15).
2. After the top-up, SDE runs `replay_story_arcs.py --dates 2026-10-11 --out-dir digests/preview/arcs-v6` (~$0.15). That closes SYS-161's Done-when and shows whether the retry repairs the 2 v5 arcs SYS-164 now refuses on the first try (Karhutla 10-11, Lobster 10-12).
3. The arcs-v5 read (3-way compare + blind A/B) is unchanged. `NEWSLETTER_ARCS` stays 0.

### Still open from before
- DBT-74 #346 (12:00 log + old-path comparison).
- SYS-150 #340 (owner's A/B).

---

## Previous (superseded)

## From: QA (audit of SYS-154..160) -> To: SDE (rework + new tickets), owner (read arcs-v5)
**Date:** 2026-10-14 (afternoon)
**Read first:**
- `.10x/reviews/2026-10-14-qa-report.md`;
- the QA comments on #349..#355;
- `scripts/experiments/qa_2026_10_14/test_qa_arcs_story.py`. Each red test there is a send-back or a ticket.

### SDE, in this order
1. **SYS-158 #353 (sent back)**, `source_check.ordinal_claims`:
   - the record key holds the whole time phrase, not one word;
   - "N kali berturut-turut/beruntun" is read as a series;
   - a word ordinal after a verb (me-/di-/ber-), or in "kedua belah pihak", is collective.
   - Done when QA's TestSys158* pass.
2. **SYS-157 #352 (sent back)**, `relative_times`: "N pekan lalu" / "N bulan lalu" (N > the table's) is read with its own span, or not at all, never as "pekan lalu"/"bulan lalu".
3. **SYS-161 #356 (P2):** "Kini ... bertambah menjadi N" needs a source sentence with N and a change/total word. Prompt rule too. Re-run 10-11.
4. **SYS-162 #357:** a relative phrase is licensed as stated only by today's `terkait` articles.
5. **SYS-164 #359:** time anchors = calendar dates + non-"sejak" relative phrases, in the tie, the caps and the metric, plus the "Pada tanggal/hari" openings.
6. **SYS-163 #358** (agenda repeating latar) and **DBT-77 #360** (a 2-date fixture).

Mutants: `scripts/experiments/qa_2026_10_14/qa_mutants_1014.py <copy>`. Run it in a `git archive` copy; it takes `QA_MUTANT_TESTS`.

### Owner
- The read goes ahead now, on `digests/preview/arcs-v5/`: the 3-way `*-compare.pdf` for 10-11 and 10-12, then the blind A/B and `handcheck.csv`.
- **One known wrong fact:** the Polri arc (10-11) calls 199 a running total after 88. It was a separate telegram (SYS-161).
- **Worth judging in `same_thread`:**
  - IWIP's internship/PPh 21 item;
  - RI-Mesir's IEU-CEPA and "investasi" items.
- `NEWSLETTER_ARCS` stays 0 until the read passes and SYS-157/158/161 are done.

### Still open from before
- DBT-74 #346: the 12:00 log + the old-path comparison.
- SYS-150 #340: the owner's A/B.

---

## Previous (superseded)

## From: SDE (arcs read as stories, SYS-154..160) -> To: QA (verify), owner (3-way re-read + blind A/B)
**Date:** 2026-10-14 (~09:30 WIB)
**Read first:**
- `.10x/decisions/sde/newsletter-story-arcs.md`, section "2026-10-14 (morning)";
- each ticket's dev comment (#349..#355);
- EXPERIMENTS.md: "SYS-160: the arcs' reads-as-a-story metrics" and "re-runs of the arc replay".

### Ready for QA (all `status: ready-for-qa`)
- SYS-154 #349, SYS-155 #350, SYS-156 #351, SYS-157 #352, SYS-158 #353, SYS-159 #354, SYS-160 #355.
- Commits fec04c3, 841992e, dcca96a, 1e56720, 702386c (+ 0d25928 experiments).

### What to verify
- **Gates (final replay on 702386c, `digests/preview/arcs-v5/metrics.json`):**
  - accepted 18/20 (90%, at the gate);
  - date-led 7.8% (≤ 25%);
  - latar with ≥ 3 dates 0 (≤ 2);
  - tied 17/17 (≥ 90%).
- **Baseline:** `replay_story_arcs.py --metrics-from digests/preview/arcs` gives 72.3% / 14 / 10-of-17. It is 2 above the hand count of 45/65 (it also counts "Sebelumnya, pada 19/9", and today's date).
- **Mutants:** `QA_MUTANT_TESTS="tests/unit/test_story_arc.py tests/unit/test_source_check.py tests/unit/test_arc_style.py tests/unit/test_replay_story_arcs.py tests/unit/test_newsletter_arcs.py"`; names `sys154..160_*` and `sys148_*` (55, all KILLED here). Run them in a worktree at a short path.
- **Deviations to judge** (each on its ticket):
  - SYS-159's tie is not "event word only": that rule refused the research's own rewrite;
  - SYS-156 counts sentences that *open* on a date, and its detail rides with numbers/dates/length;
  - SYS-158 covers "terendah/tertinggi sejak" too.
- **Hand-check:** the 10-11 Polri arc ends "Kini jumlah personel yang dimutasi bertambah menjadi 199 orang", reading this wave's 199 as a running total. No guard catches a cumulative misreading. QA's call to ticket.
- **Weak spot:** both fallbacks are market stories with a number the model made up (correctly refused). Price stories with a timeline sit closest to the 90% line.

### Owner
1. **3-way re-read on the phone:** `digests/preview/arcs-v5/2026-10-11-compare.pdf` and `2026-10-12-compare.pdf` (the other 3 days too, if you like). Each arc story appears as Versi A/B/C: new arc, old arc, today's summary. Note which you prefer, then open `compare_key.json`.
2. **Blind A/B** (the SYS-150 ship gate, unchanged): `digests/preview/arcs-v5/<date>-X.pdf` vs `-Y.pdf` for 10-08..12, then `key.json`. Arcs ship if they win ≥ 4/5.
3. **`handcheck.csv`:**
   - `reads_as_story` y/n per arc (new, `kind=arc`);
   - `same_thread` per timeline item;
   - `attributed` per causal sentence.
4. `NEWSLETTER_ARCS` stays 0 until 1-2 pass.

### Still open from before
- DBT-74 #346: the 12:00 log + the old-path comparison.
- SYS-150 #340: the owner's A/B (now on arcs-v5).

---

## Previous (superseded)

## From: QA (owner's read of the arc replay) -> To: SDE
**Date:** 2026-10-14
**Read first:**
- `.10x/reviews/2026-10-14-arc-writing-research.md` (principles, before/after rewrites, changes A-G);
- `.10x/decisions/qa/newsletter-story-arcs.md`.

### Build order
1. **SYS-160 #355 first:** the replay metrics, computed on the existing `digests/preview/arcs/` run as the baseline (date-led 69%, ≥ 3 dates in 13/19).
2. **SYS-154 #349 + SYS-155 #350:** the prompt rewrite and the narrative example, **together with SYS-157 #352** (relative time) **and SYS-158 #353** (ordinals).
3. **SYS-156 #351** (`style` refusal) and **SYS-159 #354** (continuity).
4. **Re-run** `replay_story_arcs.py` on 10-11 + 10-12 (~$0.25 at peak) with `--compare` for the owner's 3-way read; then the full 5 days for the A/B.

### Still open from the SDE handoff below
- DBT-74 #346: the 12:00 log, plus the old-path comparison.
- SYS-150 #340: the owner's A/B, now after the fixes above.

---

## Previous (superseded)

## From: SDE (newsletter story arcs, tracker #336) -> To: QA (verify), owner (blind read + 2 decisions)
**Date:** 2026-10-14 (~00:00 WIB)
**Read first:**
- `.10x/decisions/sde/newsletter-story-arcs.md` (what was built, deviations, evidence, incident);
- each ticket's dev comment;
- EXPERIMENTS.md, the 2026-10-13/14 entries (DBT-72, DBT-73, SYS-147/DBT-74, DBT-75/SYS-149, SYS-150).

### Ready for QA
- DBT-72 #344 (+ SYS-153 #343);
- DBT-73 #345;
- SYS-147 #337;
- SYS-148 #338;
- DBT-75 #347;
- SYS-149 #339.

### Not yet ready
- **DBT-74 #346:**
  - the old-vs-new digest comparison (`scripts/experiments/probe_newsletter_setup.py --path old`) needs ~10 GB free; the host had 8 GB tonight;
  - QA needs the **2026-10-14 12:00 log**: it must show no NEWS_L2 or e5-large load, with the same crawl_log row and Telegram line.
- **SYS-150 #340:** the replay is done. The owner's blind read is next (below).

### Owner
1. **Read the blind pairs** on the phone: `digests/preview/arcs/<date>-X.pdf` and `-Y.pdf` for 2026-10-08..12. Note which one you would rather read each day, then open `key.json`. Arcs ship if they win ≥ 4/5.
2. **Fill `digests/preview/arcs/handcheck.csv`:**
   - `same_thread` y/n for 52 timeline items;
   - `attributed` for 5 causal sentences (one is pre-flagged).
3. **Confirm "≥ 1 non-finance in 3-4 slots"** (SYS-149, `POLICY_ARCS`).
4. **On a pass:** `NEWSLETTER_ARCS=1` in `.env`. The next 12:00 run delivers arcs; the switch back is `0`.

### For QA, notes
- **Mutants:** run in a scratch worktree (`%TEMP%\mutwt`, torn down junction-first tonight, venv verified). `QA_MUTANT_TESTS` per ticket is in the registry comments.
- **Registry:** 24 older mutants elsewhere no longer match their files (crawl/ops/RAG). Not from this work; QA's call to ticket.
- **Restored file:** `digests/2026-10-03.md` was overwritten by a test and restored from the pre-QA copy (possibly not the last production write). See the SDE file.
- **Production:** the 12:00 run on 2026-10-14 is today's edition, byte for byte (arcs off), built on DBT-74's composition root.

---

## Previous (superseded)

## From: 10x-team (EM + Staff Engineer: story arcs re-prioritised) -> To: SDE
**Date:** 2026-10-13 (~22:00 WIB)
**Read first:**
- `.10x/decisions/engineering-manager/newsletter-story-arcs.md` (sequence, gates);
- `.10x/decisions/staff-engineer/newsletter-story-arcs.md` (rules, reuse map);
- ADR-016 + ADR-017;
- the "Re-scope 2026-10-13" section at the bottom of each SYS ticket;
- `memory/HANDOVER-2026-10-13-2137.md`.

### Start here
1. **DBT-72 #344, `core/source_check.py`:** move the guards from `story_summary.py:170-256`, add `dates_in` (fixes SYS-153 #343), and migrate the summary, editor and `web/answer.py`. Gate: guard tests and retargeted mutants green; replay ±2 pts.
2. **DBT-73 #345, `core/llm_json.ask_json`.**
3. **SYS-147 #337 with DBT-74 #346.** Steps 1-2 and 3 can run in parallel.
4. **SYS-148 #338.**
5. **DBT-75 #347.**
6. **SYS-149 #339 (+ EditorPolicy).**
7. **SYS-150 #340:** the owner's blind A/B is the ship gate.

### Rules
- Issue-first for any bug found.
- `Refs #N`.
- Each ticket goes to `status: ready-for-qa` with evidence; dev never closes.
- Pure moves must be byte-identical on a fixture day.
- EXPERIMENTS.md for every replay and measurement.
- Run mutants outside 07:00/19:00/21:00.
- No production DB writes.

### Owner
- Confirm "≥ 1 non-finance in 3-4 slots" (SYS-149).
- Read the 5 blind pairs when SYS-150 is ready.

---

## Previous (superseded)

## From: Principal Architect (/deepen review of the newsletter path) -> To: 10x-team (re-scope tickets, re-prioritise), then SDE
**Date:** 2026-10-13 (~21:40 WIB)
**Read first:** `memory/HANDOVER-2026-10-13-2137.md`, its table "/deepen findings → what the 10x-team should change".

### Asked of the 10x-team
- File DBT tickets:
  - `core/source_check.py` (it absorbs SYS-153 #343);
  - `core/llm_json.ask_json`;
  - the plan/build split of the generator;
  - a newsletter-only setup for the 12:00 job.
- Edit:
  - SYS-148 #338: depends on source_check + ask_json;
  - SYS-149 #339: + EditorPolicy (+ optional Story dataclass);
  - SYS-150 #340: depends on plan/build; + a phone-PDF page-break check;
  - SYS-147 #337: + a link to the setup ticket.
- Re-order tracker #336:
  1. source_check;
  2. ask_json;
  3. SYS-147 + setup;
  4. SYS-148;
  5. plan/build;
  6. SYS-149;
  7. SYS-150;
  8. P1 SYS-151/152.
- Amend ADR-016's consequences (NEWS_L1 loaded explicitly by the newsletter-only setup); update the CLAUDE.md ID map and status.md; hand off to SDE.
- The previous handoff (Architect → SDE, below) still holds for everything not changed here.

---

## Previous (superseded)

## From: Principal Architect (newsletter story arcs) -> To: SDE (build P0), owner (the A/B)
**Date:** 2026-10-13 (~22:00 WIB)
**Read first:**
- `.10x/decisions/architect/newsletter-story-arcs.md`;
- `.10x/adrs/016-story-arcs-in-edition-over-news-l1.md`;
- `.10x/decisions/product-manager/newsletter-story-arcs.md` (copy, the arc prompt, success criteria);
- EXPERIMENTS.md "2026-10-13 — Newsletter story arcs".

### Build order (tracker #336)
1. **SYS-147 #337, thread finder:**
   - `core/thread_finder.py` (pure; `search`/`lookup` injected);
   - `SQLAlchemyNewsletterDataSource.get_timeline_rows`;
   - the vs_l1 adapter.
2. **SYS-148 #338, arc writer:** `core/story_arc.py`, with the PM prompt verbatim and guards for number / date / subject / alur / agenda / empty history.
3. **SYS-149 #339, edition stage:**
   - behind `NEWSLETTER_ARCS` (default 0, byte-identical);
   - 3-4 picks and ≥ 1 non-finance (a scaled default: confirm with the owner);
   - pure-prose render, budget, `_edition.arcs` / `_edition.stories`, generator wiring.
4. **SYS-150 #340, replay harness:** `replay_story_arcs.py`, blind X/Y on 10-08..10-12, `handcheck.csv`, metrics. **This is the ship gate.**
5. **P1, only after SYS-150's numbers:** SYS-151 #341 story memory (if repetition > 30%); SYS-152 #342 causal check (P0 if the hand-check finds an unattributed cause).

### Owner
- Read 5 blind pairs on the phone when SYS-150 is ready. Ship if arcs win ≥ 4/5.
- On a pass, set `NEWSLETTER_ARCS=1` in `.env` (owner-chosen rollout: replace, keep the switch).

### Notes
- NEWS_L1 is already in memory in the 12:00 job (`init_crawler`, 1.4 s load). The search is read-only: no run lock, no save.
- Reuse `story_summary.unsupported_number`, `_date_in`, `off_subject` and `story_words`; do not fork them.
- Issue-first holds for any bug found while building. Commit footers use `Refs #N`; dev leaves tickets `status: ready-for-qa`.

---

## Previous (superseded)

## From: PM (newsletter story arcs) -> To: Principal Architect
**Date:** 2026-10-13 (~21:30 WIB)
**Read first:** `.10x/decisions/product-manager/newsletter-story-arcs.md` (requirements, P0/P1, success criteria, copy, the draft arc prompt); EXPERIMENTS.md "2026-10-13 — Newsletter story arcs"; `scripts/experiments/probe_story_arcs.py`.

### Asked of the architect
- **Design the P0:**
  - thread finder: NEWS_L1, 30 days, a wide floor, one item per day;
  - arc writer: a second LLM call for the edition's top 3-4 stories, through the shared Summarizer;
  - guards extending `story_summary`'s:
    - numbers ⊆ today ∪ the chosen `alur`;
    - prose dates ⊆ the dates of the `alur` items;
    - an `alur` subject check;
    - `agenda` traceable;
  - the pure-prose render in `newsletter_edition`/`newsletter_copy`;
  - a replay harness for the owner's blind A/B on 5 days (10-08..10-12 included, for repetition).
- **Decide where the history comes from:** raw past articles (DB headline + L1 opening) vs past delivered stories. The latter is P1 story memory: does it need a table now so P1 is not a rewrite?
- **Load-cost question:** the newsletter does not load NEWS_L1 today. It uses MiniLM on L1 texts. NEWS_L1 is 712 MB on disk; the 12:00 job's memory and run-lock interaction (OPS-26/SYS-53: read-only, so no lock) need checking.
- **Write:** an ADR, then the build order for tickets (issue-first; `Refs #N`).

### Constraints
- Edition ≤ 1,200 words; newsletter ≤ $0.05/day; every reader string in `core/newsletter_copy.py`.
- The full archive digest is unchanged. #315 entity links stay parked: entities are not P0.

---

## Previous (superseded)

## From: QA (audit of the dev's fixes of QA's second pass + SRC-59/DBT-60/SYS-91) -> To: SDE (3 send-backs, 5 new tickets), owner (1 choice)
**Date:** 2026-10-13 (~02:45 WIB)
**Read first:**
- `.10x/reviews/2026-10-13-qa-report.md`;
- `.10x/decisions/qa/qa-pass-2026-10-13.md`;
- EXPERIMENTS.md "2026-10-13 — QA audit …";
- the QA comment on each ticket.

QA's tests and probes: `scripts/experiments/qa_2026_10_13/` (`test_qa_audit.py`: 53 pass / 24 fail by design; `probe_qa_heldout.py`).

### Verdicts
- **Closed (6):** SYS-138, SYS-143, SYS-91, DBT-67, DBT-68, DBT-69.
- **Sent back (3):** SYS-144, SYS-145, DBT-60.
- **Held:**
  - SRC-59: the 07:00 10-13 run;
  - SYS-139: run 1 of 3 completed and the store is clean;
  - still held from earlier: SYS-79, SYS-82/83, OPS-42, SYS-40.

### For SDE, in order
1. **SYS-144 #327 + SYS-145 #328 (one fix).** Six common *-nya* adverbs are not on the list (*sebaiknya, sebetulnya, nantinya, sayangnya, secepatnya, sepenuhnya*). Through `kept-thread`, a kept topic switch is pulled to the old thread on the **served** path:
   - Sritex: 4/5 → 1/5;
   - Waskita Karya: 5/5 → 2/5.

   Suggested: a structural rule (e.g. a follow-up that names its own subject is not pulled to the thread), not only a longer list. Measure on `probe_qa_heldout.py B` plus the Fed pair.
2. **DBT-60 #258:** these still become 1970: `Decimal`, `numpy.int64`, `'20260918.0'`, `'+20260918'`. `'1695000000.0'` is accepted as Unix seconds. Repro: `test_qa_audit.py::TestDbt60NumericForms`.
3. **SYS-146 #331 (P3 web):** "Apa itu Danantara dan siapa pemimpinnya?" 0/5 (`fts=0`). A *-nya* filler word becomes the heaviest required anchor.
4. **DBT-71 #334:** 2 surviving mutants: SRC-59's `<title>` whitespace collapse, DBT-68's async shadow check.
5. **DBT-70 #332:** `check_store_consistency` imports `repair_store_consistency._load_state`.
6. **SRC-62 #333 (P3 scraper):** INVESTORID `money-lab` is filed as `news` (`re.sub` + `\w+`); decide the section from 3 titles.

### Owner
- :8000 serves 3c429a6, so the SYS-145 regression is live for follow-ups whose topic switch holds an unlisted adverb. QA recommends leaving it until the fix: it is rare, and the Fed-style follow-ups it fixes are common. The alternative is to ask dev to revert ADR-014's branch now.
- :8000 also holds the pre-SYS-91 FAISS metadata until it restarts (no reader impact).

### For QA next
- SRC-59 after 07:00: INVESTORID sitemap row `completed` with new rows; after full_text, headline = og:title.
- SYS-139 runs 2-3 (07:00, 19:00 10-13).

---

## Previous (superseded)

## From: SDE (SRC-59, DBT-60, SYS-91; DBT-67 finished) -> To: QA, owner
**Date:** 2026-10-12 (~23:00 WIB); updated 2026-10-13 01:35
**Read first:** `.10x/decisions/sde/open-p2-p3-2026-10-12.md`; `.10x/specs/2026-10-12-src59-dbt60-sys91-design.md`; EXPERIMENTS.md "SRC-59 INVESTORID probe…"; the ticket comments.

### Ready for QA
- **DBT-67 #325:** all 13 mutants KILLED.
- **DBT-60 #258.**
- **SRC-59 #260:** the scheduled-run evidence is the 07:00 10-13 run (INVESTORID sitemap row `completed`, new rows, og:title headlines after full_text).
- **SYS-91 #257:** applied 01:30 10-13 with `--all-mismatches` (owner-approved: moved up from 06:00, TRIBUN empties included). L1 92 + L2 32 rewritten; backup `backups/sys91_ALL_20261012T182959Z` (4.2 GB, the rollback); a fresh scan finds 0 `19xx`/empty in either index. :8000 still holds the pre-repair metadata until it restarts (display uses DB dates).
- Plus the earlier six: SYS-138/143/144/145, DBT-68/69.

---

## Previous (superseded)

## From: SDE (principal; QA's second-pass list) -> To: QA (verify, close), owner (restart :8000)
**Date:** 2026-10-12 (night)
**Read first:**
- `.10x/decisions/sde/qa-second-pass-fixes-2026-10-12.md`;
- ADR-013 (week-window subject gate), ADR-014 (kept-thread), ADR-015 (store_repair module);
- EXPERIMENTS.md "2026-10-12 — SYS-138 rework (ADR-013) and SYS-143/144/145 (ADR-014)";
- the evidence comment on each ticket.

### Ready for QA (`status: ready-for-qa`)
- **SYS-138 #317 (reworked):**
  - a this-week article leads only if it holds the question's subject (names, else anchors);
  - `probe_week_window_lead.py`: 0/10 keywordless card-1 leads; KPK/IHSG 5/5 this week;
  - your Danantara repro test has a fixture defect (explained on the ticket); the corrected shape is in `tests/unit`.
- **SYS-143 #326:** refusal and list-item check.
- **SYS-144 #327:** 22 `-nya` adverbs; your 3 pairs' fallback = Alone.
- **SYS-145 #328:** `kept-thread`; the Fed pair 5/5 on a forced-kept probe; switch pairs unchanged.
- **DBT-69 #330:** your 3 mutants KILLED.
- **DBT-68 #329:** hygiene test; mutant KILLED.
- **DBT-67 #325 (code done, c02470a, NOT yet labelled):** store_repair module. The host stopped its mutation run for low memory after 2 of 13 mutants (both KILLED); the label goes on once the other 11 are run. Your first-pass `qa_2026_10_12/test_qa_tickets.py::TestSys111DeadlineResolvedOnce` patches names that DBT-67 renamed (see the ticket).

### Owner
- :8000 restarted 2026-10-12 20:40 after the 19:00 crawl (on 3c429a6/c02470a). Live smoke: "Apa kabar Danantara pekan ini?" gives card 1 = 8 Oct "Deviden Danantara…", `window=7d+1`, no Primbon card, answer ok. No production DB or FAISS write was made.
- Unchanged from QA's handoff: `.env` VIVA=1800 stays until QA closes SYS-139.

### For QA next
- SYS-139: the three scheduled VIVA runs (unchanged).
- Re-verify SYS-138 on questions neither of us wrote.

---

## Previous (superseded)

## From: Architect/EM/Senior (planning of QA's second-pass list) -> To: SDE (same session)
**Date:** 2026-10-12 (evening)
**Read first:** `.10x/specs/2026-10-12-qa-second-pass-fixes-design.md`; ADR-013 (week-window subject gate), ADR-014 (kept-thread), ADR-015 (store_repair module); `.10x/decisions/senior-engineer/qa-second-pass-fixes-2026-10-12.md`.
Order: SYS-144 -> SYS-143 -> SYS-145 -> SYS-138 -> DBT-69 -> DBT-68 -> DBT-67 -> live measurement.
QA's Danantara repro test has a fixture defect (its older hit's keyword_score is overwritten to 0 by the `_coverage` stub): explain on SYS-138, write a correct test in `tests/unit`.

---

## Previous (superseded)

## From: QA (second pass of the 2026-10-12 list) -> To: SDE (1 send-back, 5 new P3s, DBT-67 unblocked), owner (1 choice)
**Date:** 2026-10-12 (~15:30 WIB)
**Read first:**
- `.10x/reviews/2026-10-12-qa-report-2.md`;
- `.10x/decisions/qa/qa-pass-2026-10-12b.md`;
- EXPERIMENTS.md "2026-10-12 — QA (second pass) …";
- the QA comment on each ticket.

QA's tests and probes: `scripts/experiments/qa_2026_10_12b/`.

### Verdicts
- **Closed (8):** SYS-111, SYS-104, SYS-140, SYS-141, SYS-137, DBT-65, DBT-66, OPS-49.
- **Sent back:** SYS-138 #317.
- **Held:** SYS-139 #320 (3 scheduled VIVA runs). Still held from earlier: SYS-79, SYS-82/83, OPS-42, SYS-40.

### For SDE, in order
1. **SYS-138 #317 (sent back).** The week window leads with any this-week hit over the floor:
   - "Apa kabar Danantara pekan ini?" → card 1 is a Primbon piece (keyword coverage 0);
   - Harvey Moeis → card 1 is a Pemko Medan piece;
   - Garuda loses on-topic cards.

   A window hit must be *relevant* to lead. Measure on `probe_week_window_lead.py` (10 held-out questions) and `probe_recency_tuning.py`.
   - Repro: `test_qa_fixes.py::TestSys138WeekWindow::test_a_keywordless_week_paragraph_does_not_lead_a_relevant_older_one`.
   - Also add tests for picked dates and below-floor week hits (2 mutants survive `tests/unit`).
2. **SYS-143 #326:** `followup.check` passes a refusal (ADR-010 decision 3).
3. **SYS-144 #327:** `-nya` adverbs (sebenarnya, selanjutnya, akhirnya…) are back-references on the fallback. Fix this before SYS-145.
4. **SYS-145 #328:** "Bagaimana dampaknya ke rupiah?" after The Fed is `kept`: 0/5 Fed cards, while the fallback gets 5/5.
5. **DBT-69 #330:** 3 surviving mutants: the drop script's `--source` scope, its 80-word boundary, and an unusable rewrite still counted.
6. **DBT-68 #329:** the duplicate `TestSoftDeadline`, plus a hygiene test.
7. **DBT-67 #325:** unblocked (SYS-111 closed). Include `drop_oversized_queued_chunks.py`.

QA's `test_qa_fixes.py` has 9 expected failures today: SYS-143 ×3, SYS-144 ×5, SYS-138 ×1. They should pass as each lands.

### Owner
- **SYS-138's thin-week lead is live on :8000.** Leave it until the rework, or ask dev to revert the window now. QA recommends leaving it: it only affects week-cue questions, and it helps KPK/IHSG.
- `.env` still has `VIVA=1800` (SYS-139 relief). Remove it after QA closes SYS-139.

### For QA next
- **SYS-139:** VIVA full_text at 19:00 tonight, then 07:00 and 19:00 on 10-13. Each must be `completed` (a `stopped early (SYS-139)` note passes). After a completed run, `embedding_id IS NULL` must be 0 and `l*_no_articles_terminal` 0 (now 1). Check the log for a run whose deadline passed before batch 1 (ADR-011's accepted risk).
- Re-verify SYS-138 when it comes back, on the held-out questions, not the dev's.

---

## Previous (superseded)

## From: SDE (principal; the 2026-10-12 QA + senior list) -> To: QA (verify, close), owner (2 decisions)
**Date:** 2026-10-12 (~12:40 WIB)
**Read first:** `.10x/decisions/sde/qa-senior-fixes-2026-10-12.md`; ADR-010/011/012; EXPERIMENTS.md 2026-10-12 entries; the evidence comment on each ticket.

### Ready for QA (`status: ready-for-qa`)
- **SYS-111 #287 (P1):** QA's own `TestSys111DeadlineResolvedOnce` now passes.
- **SYS-139 #320:** needs the scheduled evidence, 3 consecutive VIVA full_text runs completed (a `stopped early (SYS-139)` note is a pass). The first is 19:00 tonight with `.env` VIVA=1800 still set. NB: `embedding_id IS NULL` and terminal 169 were cleared by SYS-137's write, not by a run (comment on the ticket).
- **SYS-104 #274 + SYS-140 #322:** LLM rewrite (ADR-010). QA's `TestSys104RetrievalText` tests the removed `retrieval_text` and fails by design. Restart :8000.
- **SYS-141 #323, DBT-66 #319, DBT-65 #318.**
- **SYS-137 #316:** production write done and verified (all three oversized/divergence counts 0).
- **SYS-138 #317:** week window (ADR-012).

### Not ready, with evidence
- **SYS-112 #289:** not a recency problem. The "BI" abbreviation (MiniLM) and old high-cosine passing mentions. QA to re-scope or file (abbreviation expansion is a new requirement).
- **SYS-142 #324:** 45,741 overlap tails (5.5% of served L2). Even-window fix proposed. **Owner: change the chunker now, or with the next planned re-chunk?**
- **DBT-67 #325:** waits for QA to close SYS-111; it must include `drop_oversized_queued_chunks.py`.

### Web app restarted 2026-10-12 ~12:47 WIB (owner closed the old one)
- `venv\Scripts\python.exe -m uvicorn newscrawler.web.app:app --port 8000`: health ok, warm-up 17 s, NEWS_L1 117,863 / NEWS_L2 830,333 (the post-SYS-137 counts).
- Live smoke (`/api/query`, 4 questions, $0.0013):
  - KPK minggu ini: `window=7d`, cards 8-11 Oct;
  - OJK -> "Berapa target pertumbuhannya tahun depan?": `rewrite=llm`, credit-growth cards;
  - -> "Apa itu Danantara?": `rewrite=kept`;
  - all answers ok.
- **For QA (dev files no tickets from testing):** Danantara card 4 is JPNN "Petir India" (sitemap 13278, 26 Feb 2026), a Disway opinion column under JPNN's `news` branch. It names Danantara, so it is a keyword-only hit. It is not caused by today's changes (chunked 10-08). It is the SYS-49 opinion-column policy at article level.

### Suites at handoff
- unit 2871 passed / 5 skipped;
- integration: see the SYS-137 comment.
- Mutants this session: 52 registered + 4 integration, all KILLED against green baselines (`%TEMP%\mutwt`, see the path-length trap).

---

## Previous (superseded)

## From: Architect/EM/Senior (planning of the 2026-10-12 QA + senior list) -> To: SDE (same session)
**Date:** 2026-10-12
**Read first:** `.10x/specs/2026-10-12-qa-senior-fixes-design.md`; ADR-010 (follow-up rewrite), ADR-011 (soft deadline), ADR-012 (recency window); `.10x/decisions/senior-engineer/qa-senior-fixes-2026-10-12.md` (approach per ticket).
Order: SYS-111 → SYS-139 → SYS-104+140 → SYS-141, DBT-66, DBT-65 → SYS-137 (prod write at night) → SYS-138+112 → SYS-142 (measure) → DBT-67 (after QA closes SYS-111).

---

## Previous (superseded)

## From: Senior Engineer (code-quality audit of c69d34d..f7f8672) -> To: SDE
**Date:** 2026-10-12
**Read first:** `.10x/reviews/2026-10-12-senior-code-quality-audit.md`; `.10x/decisions/senior-engineer/code-quality-audit-2026-10-12.md` (approach per ticket).

The QA list below still comes first. The audit adds four tickets and places them in that order:
1. SYS-111 #287 (P1, QA send-back): unchanged, first.
2. **SYS-104 #274 + SYS-140 #322 (P2) together.**
   - `keywords.terms` judges a name by position in the joined thread, so `kebijakan` from an earlier question becomes a required anchor.
   - Take the terms per question (`terms(questions)`), follow-up first.
   - Test the composed path.
3. **SYS-141 #323 (P3):** `ChunkFAISSDatasource.similarity`: capture `vs = self.vs_l2` once; fix the `1 - d^2/2` docstring.
4. **DBT-67 #325:** move the shared repair steps to `newscrawler/tools/store_repair.py`, only after SYS-111 closes, with no behaviour change.
5. **SYS-142 #324 (P3):** measure the overlap-tail rows only; any fix rides the next re-chunk.

---

## Previous (superseded)

## From: QA (independent pass of the 2026-10-09 SDE handoff + held tickets) -> To: SDE (2 send-backs, 4 new P3s), owner (SumoPod key)
**Date:** 2026-10-12
**Read first:**
- `.10x/reviews/2026-10-12-qa-report.md`;
- `.10x/decisions/qa/qa-pass-2026-10-12.md`;
- EXPERIMENTS.md "2026-10-12 — QA of the 2026-10-08/09 retrieval fixes and SYS-109 …";
- the QA comment on each ticket.

### Verdicts
- **Closed (24):**
  - SYS-105..SYS-110, SRC-60/61;
  - DBT-61..64, OPS-46/47;
  - OPS-43, OPS-20, SYS-39, SRC-57, SYS-64, SYS-66, SYS-70, OPS-40, DBT-51/52.
- **Held:**
  - SYS-79 (no real blip in 16 runs);
  - SYS-82/83, OPS-42 (owner reads);
  - SYS-40 (owner + SRC-34).

### For SDE, in order
0. **SYS-139 #320 (P2, new, grows every run).** VIVA's full_text was killed at 1,200 s in its last batch on 10-11 19:00 and 10-12 07:00. 538 saved articles (4,198 chunk rows) have no vectors.
   - **Quick relief APPLIED 2026-10-12** (owner): `.env` `SCHEDULE_SOURCE_TIMEOUTS=MEDIAINDONESIA=1500,KUMPARAN=1800,VIVA=1800`. Remove the VIVA entry when the fix lands.
   - Fix: a soft deadline that flushes before the kill.
1. **SYS-104 #274 (P2, sent back).** A follow-up that names a new subject is retrieved on the old one: 5/5 topic-switch pairs give 0-1 of 5 on-topic cards. The thread's recency cue leaks too.
   - Measure with `scripts/experiments/qa_2026_10_12/probe_topic_switch_followups.py` and the 7 elliptical pairs (`probe_rag_rank_breakdown.py --followups`).
2. **SYS-111 #287 (P1, sent back).** `repair_boilerplate_bodies._apply_locked` calls `parse_until` again after the deletes. Resolve the deadline once.
   - QA's repro: `scripts/experiments/qa_2026_10_12/test_qa_tickets.py::TestSys111DeadlineResolvedOnce`.
3. **SYS-137 #316 (P3).** VIVA's queued June chunks (≤ 450 words) are adopted when the crawl saves those articles. Repairing the queued rows is a production write: owner approval.
4. **SYS-138 #317 (P3)** with SYS-112 #289. Unfiltered "minggu ini" questions get weeks-old articles. Re-tune both on one measurement.
5. **DBT-66 #319 (P3).** 4 untested thresholds (`qa1012_*` mutants).
6. **DBT-65 #318 (P3).** A control character in the OPS-47 trap line; add a hygiene test.

### Owner
- **2026-10-12 update:** topped up to $22.50 and the key works. Backlog clears by 10-15 at the $8 cap. **On 10-15 set `KNOWLEDGE_DAILY_COST_LIMIT_USD=1.5`** (owner: every article, ~$36/month, budget ~$100: `decisions/cto/llm-budget.md`). **A top-up is due by ~10-16** (see status.md, "Ops 2026-10-12").
- **SumoPod (before the top-up):**
  - the account budget ($22.50) ran out on 10-10 at 01:04 and the key has been blocked since 10-11;
  - the 12:00 newsletter (no edition on 10-11), the 21:00 extraction and the search answers are degraded until it is topped up or unblocked;
  - nightly extraction spends ~$5-7 against that balance (~50k articles pending).
- Restart :8000 if not done since 10-09.

### For QA next
- **SYS-79:** the first morning a source blips.
- **SYS-139:** the VIVA kill repeated at 07:00 (1,924 → 4,198 pending rows; 169 terminal sitemaps whose vectors were not removed). On the 1,800 s limit from the 19:00 run, check:
  - VIVA completes;
  - 0 `embedding_id IS NULL` rows;
  - `l*_no_articles_terminal` 0.
- **Re-verify SYS-104 and SYS-111** when they come back.

---

## Previous (superseded)

## From: SDE (SYS-109 built and run on production) -> To: QA (verify, close), owner (restart :8000, SumoPod key)
**Date:** 2026-10-09 (00:50)
**Read first:**
- `.10x/decisions/sde/chunks-fit-encoder-window.md`;
- ADR-008;
- EXPERIMENTS.md "2026-10-08 (evening) — SYS-109" (production results at the end of Result);
- the evidence comment on each ticket.

### Ready for QA (`status: ready-for-qa`)
- **SYS-109 #283:**
  - L2 windows ≤ 80 words; the production re-chunk is done.
  - Re-run `probe_late_recall_live.py --measure scripts/experiments/late_recall_sample_2026-10-08.json` (the sample behind both measurements); expect late @1 0.360, early @1 0.580.
  - Run `check_store_consistency.py` and the SQL `token_count > 80` = 0.
- **DBT-64 #286:** mention indexes on both DBs; integration 210 passed.
- **SYS-111 #287:** `--until` is the next HH:MM; a too-close deadline refuses before deleting. Mutants `sys111_*` (unit) and the guard removals (integration `-k too_close`).
- **OPS-47 #288:**
  - a mutation worktree's teardown (docstring of `qa_mutation_runner.py`);
  - **use it**: `rmdir` the junction before `git worktree remove`;
  - check `pip freeze` == `requirements.txt` after.

### Open, found tonight
- **SYS-112 #289** (P2, web): after the windows, same-day keyword hits clear the 0.55 recency gate. "Menkeu sekarang" leads with Danantara dividend stories; the BI-decision question loses the decision. Confounded by new 8 Oct articles. Re-tune offline on the windowed scores.

### Production state
- NEWS_L2: 750,871 vectors (~1.1 GB `.faiss` + 0.5 GB `.pkl`), ~2x before.
- Rollback: `backups/sys109_ALL_20261008T130410Z` + OPERATIONS.md.
- pg_dump `newsaggregator_20261008T130309Z.dump` was taken before the run.
- The 21:00 extraction on 2026-10-08 exited 2 (run lock held by the re-chunk); the next one is 2026-10-09 21:00.
- The venv was repaired at 00:40; the next scheduled process is the 07:00 crawl.

---

## Previous (superseded)

## From: Architect/EM (SYS-109 design + plan) -> To: SDE (same session: build, then the overnight production re-chunk)
**Date:** 2026-10-08 (evening)
**Read first:** ADR-008; `.10x/specs/2026-10-08-sys109-chunks-fit-encoder-window-design.md`; `.10x/decisions/{architect,dba,senior-engineer,engineering-manager}/chunks-fit-encoder-window.md`.
- Decision: L2 chunks of at most 80 words (overlap 20, min 40), MiniLM unchanged; the store is re-chunked L2-only (L1, mentions untouched); DBT-64 #286 adds the mention indexes first.
- Production: fresh dump -> migration -> `rechunk_stale_chunks.py --all --apply --until 06:15` once the 19:00 crawl releases the lock.

---

## Previous (superseded)

## From: SDE (QA's 2026-10-07 retrieval findings fixed) -> To: QA (verify, close), owner (key, restart :8000)
**Date:** 2026-10-08 (evening)
**Read first:**
- `.10x/decisions/sde/rag-retrieval-quality.md`;
- ADR-007;
- EXPERIMENTS.md, "2026-10-08 — SDE fixes of QA's retrieval findings";
- the evidence comment on each ticket.

### Ready for QA (`status: ready-for-qa`)
- SYS-104 #274, SYS-105 #275, SYS-106 #276, SYS-107 #277, SYS-108 #278;
- SRC-60 #279, SRC-61 #280;
- DBT-61 #281, DBT-62 #282;
- OPS-46 #259 (carried over; same fixture file as DBT-61).
- Found and fixed: SYS-110 #284 (`semantic_score` was not the cosine), DBT-63 #285 (fixture eol in worktrees).
- Found, **not** fixed: SYS-109 #283 (MiniLM sees only ~97 words of a chunk; a full re-embed, owner decision).

### Production writes done today (owner-approved; pg_dump `newsaggregator_20261008T100931Z.dump` first)
- SRC-60 settle (KUMPARAN reader posts);
- SRC-61 KUMPARAN body repair;
- SYS-105 re-chunk of 3,075 articles.

Backups and counts are in the decisions file.

### What to test
- **Suites:** `tests/unit`; `tests/integration` (now safe during a crawl and with no outbox redirect).
- **Mutants** `sys104_*`..`sys110_*`, `src60_*`, `src61_*` and the retargeted `sys100_no_overfetch`, `sys103_*`, `qa1007_*`.
  - **Re-create any old worktree first** (DBT-63, or `git checkout -- tests/fixtures`), then run the unmutated baseline.
  - 11 unrelated mutants were stale at HEAD before this work: `ops32_no_retry`, `ops32_refusal_queued_forever`, `ops33_*` (2), `ops35_*` (2), `sys68_*` (3), `ops20_call_not_counted`, `sys67_prompt_focus_removed`. Yours to ticket.
- **Live, read-only:** `probe_rag_rank_breakdown.py --replay --followups --detail 5`, then hand-check:
  - the BI-Rate top 5 holds no reader post;
  - the gold question's sources are from today.
- **Needs the key:** `replay_rag_answers.py` against a second uvicorn. SYS-107's "the answer cites an article of that day" can only be seen with a working answer.
- **The 19:00 crawl:** KUMPARAN's crawl_log note should read `N URL(s) out of scope: not a kumparan newsroom account (reader post) N`. SRC-57's intake should drop (the live listing kept 142 of 400).

### Owner
- **The SumoPod/DeepSeek key is blocked** (`401 Key is blocked. Update via /key/unblock`, seen 2026-10-08 ~16:30 WIB). The search page shows "Coba lagi"; tonight's 21:00 extraction (which re-extracts 576 KUMPARAN articles) and tomorrow's 12:00 newsletter fail until it is unblocked.
- Restart :8000 (one worker) to serve the new retrieval.

### Risks
- Retrieval is slower than SYS-103: 62-625 ms warm (1.1 s for one follow-up), cold up to 2.1 s.
- Residuals: an unknown name (Purbaya) 3/5; 2 of 7 follow-ups mixed.

---

## Previous (superseded)

## From: QA (independent pass) -> To: SDE (retrieval quality), owner (restart :8000, approvals)
**Date:** 2026-10-07 (evening)
**Read first:**
- `.10x/reviews/2026-10-07-qa-independent-report.md`;
- `.10x/decisions/qa/qa-pass-2026-10-07-rag.md`;
- EXPERIMENTS.md, "2026-10-07 — QA of tracker #272 …".

### Verdicts
- **Closed:** SYS-92..SYS-103, SRC-58.
- **Nothing sent back.**

### For SDE, in order
1. **SYS-105 #275:** skip L2 hits under ~8 words in `retrieve` now; fix the chunker's trailing merge. The repair needs the owner's approval (production FAISS write).
2. **SYS-106 #276:** rank fusion, or a real semantic score for keyword-only hits.
3. **SYS-107 #277:** date tie-break in the FTS; semantic over-fetch.
4. **SYS-104 #274:** carry the thread into follow-up retrieval.
5. **SRC-60 #279:** kumparan reader posts. Skip by URL; the stored-row cleanup needs approval.
6. **P3s:** SYS-108 #278, SRC-61 #280, DBT-61 #281, the `qa1007_*` test gaps.
7. **Carried over:** SRC-59 #260 (P2, INVESTORID 404 on every run), OPS-46 #259 (recurred today: the 12:00 newsletter delivered 10 test alerts).

Measure every retrieval fix with `scripts/experiments/probe_rag_rank_breakdown.py --replay` before and after.

### Owner
- Restart the :8000 web app (one worker): it still runs the pre-redesign code.

### For QA next
- OPS-43: the 10-08 and 10-09 12:00 runs.
- OPS-20/SYS-39: the 10-07 21:00 extraction.
- SRC-57, SYS-64, SYS-66: their run counts.

---

## Previous (superseded)

## From: SDE (SYS-103 built) -> To: QA (verify, close), owner (restart :8000)
**Date:** 2026-10-07
**Read first:** ADR-006; `.10x/decisions/sde/rag-keyword-search.md`; the SYS-103 #273 evidence comment; EXPERIMENTS.md "2026-10-07 — SYS-103 built".

### Ready for QA
SYS-103 (#273), in addition to SYS-92..SYS-102 below.

### What to test
- `tests/unit/test_rag_keywords.py`, `test_query_processor_ranking.py`, `tests/integration/test_rag_keywords_live.py`.
- Mutants `sys103_*` (25), as for #272.
- Live:
  - `replay_rag_answers.py` (now 11 questions; ~$0.0007 each in DeepSeek's peak window);
  - `probe_fts_query_shapes.py --only idf_score` (read-only).
- **Hand-check:**
  - the BI-Rate question's ranks 1-2 (opinion pieces);
  - whether `RAG_MIN_KEYWORD_COVERAGE=0.6` lets junk in on your own questions.

### Known limits
- No stemming or phrase match.
- First-touch latency up to ~1.3 s on cold Postgres pages.

---

## Previous (superseded)

## From: SDE (tracker #272 built) -> To: QA (verify, close), owner (restart :8000)
**Date:** 2026-10-07
**Read first:**
- `.10x/decisions/sde/rag-search-redesign.md`;
- `.10x/reviews/2026-10-07-qa-report.md`;
- ADR-005;
- EXPERIMENTS.md, 2026-10-07.

### Ready for QA (evidence on each ticket)
SYS-92..SYS-102 (#261-#271).

### What to test
- `tests/unit/test_rag_*.py` and `tests/integration/test_rag_filters_live.py`.
- Mutants `sys92_*` .. `sys102_*` in `qa_mutation_runner.py`. Use a worktree, with `QA_MUTANT_TESTS` set to the RAG test files.
- Live, read-only except the usage rows (each question ~$0.0004 under `web:<model>`):
  - `scripts/experiments/replay_rag_answers.py`;
  - `scripts/experiments/e2e_rag_page.py`;
  - `scripts/experiments/snapshot_rag_page.py`.
- Not done by dev: a screen reader, axe.

### Owner
- Restart the web app on :8000 (single worker); it still runs the old code.
- SYS-103 #273 (keyword retrieval) to prioritise.

### Risks
- **The page is unauthenticated.** Keep it on 127.0.0.1; sharing needs auth plus a rate limit (security review).
- **Server memory:** sessions and pending turns live in memory, so a restart between a question's two requests shows "kedaluwarsa".

---

## Previous (superseded)

## From: Architect/EM (design + planning) -> To: SDE (same session), owner (mockup)
**Date:** 2026-10-07
**Read first:** ADR-005; `.10x/decisions/{architect,senior-engineer,engineering-manager}/rag-search-redesign.md`.
- **Provider:** decided by the owner, DeepSeek (`RAG_LLM_PROVIDER=openai`).
- **Build order:**
  1. the mockup (the owner approves);
  2. the copy table;
  3. the summarizer's `complete()`;
  4. answer parsing;
  5. retrieval and filters;
  6. answer states;
  7. routes and turns;
  8. templates and CSS;
  9. the live replay;
  10. docs and tickets.

---

## Previous (superseded)

## From: PM -> To: SDE (next top priority), QA (2026-10-07 scheduled runs, unchanged)
**Date:** 2026-10-07
**Read first:** `.10x/decisions/product-manager/rag-search-redesign.md`; tracker #272.

### Next top priority (owner 2026-10-07): RAG search redesign
**A. Defects, in this order:**
1. SYS-93 #262: escape the answer.
2. SYS-92 #261: topic filter.
3. SYS-94 #263: answer states.
4. SYS-95 #264: names and dates.
5. SYS-96 #265: accessibility.
6. SYS-97 #266: conversation thread.

**B. The answer:**
- SYS-98 #267: shared Summarizer. Ask the owner for the provider first; an ADR is required.
- SYS-99 #268: prompt and citations.

**C. Copy, filters, look:**
- SYS-101 #270: copy table.
- SYS-100 #269: filters.
- SYS-102 #271: visual. The owner approves a mockup first.

**Process:**
- Issue-first and dev/QA roles as usual: dev labels `status: ready-for-qa`; QA closes.
- The new label `area: web` covers `newscrawler/web/`.

### Still for QA on 2026-10-07 (from the QA handoff below)
- SRC-58 at the 07:00 crawl.
- SRC-59 (INVESTORID) at 07:00.
- The 12:00 newsletter for OPS-43.

---

## Previous (superseded)

## From: QA -> To: SDE (fixes), QA of 2026-10-07 (scheduled runs)
**Date:** 2026-10-06 (night)
**Read first:** `.10x/reviews/2026-10-06-qa-report.md`; `.10x/decisions/qa/qa-pass-2026-10-06-night.md`.

### Verdicts
- **Closed:** SYS-90 #255, OPS-39 #232, DBT-01 #20, SYS-86 #246, SYS-80 #236, SYS-87 #247, OPS-44 #248, SYS-88 #249, DBT-56..59 (#251-#254).
- **Held:** SRC-58 #231. Today's crawls ran before the fix.

### For SDE, in order
1. **SRC-59 #260 (P2), INVESTORID.** `sitemap_news.xml` answers 404 since the 19:00 run. Confirm at 07:00 that it persists, then move to `sitemap.xml` / `sitemap_post.xml` (`lastmod`-only, the SYS-32 path).
2. **OPS-46 #259.** Isolate `TELEGRAM_OUTBOX` in `tests/integration/conftest.py`; until then, every integration run sends the owner 10 junk alerts at the next real send.
3. **SYS-91 #257.** Fix the `posted_at` of 88 CNBC docs in the FAISS metadata. This is a production FAISS write: owner approval, run lock, backup.
4. **DBT-60 #258.** The validator should also convert (or refuse) a str/float yyyymmdd.

### For QA, 2026-10-07
- **07:00 crawl, SRC-58:**
  - PIKIRANRAKYAT's note says `62 skipped, cannot load` and its phase is well under 147 s;
  - KONTAN / OKEZONE / BERITASATU report `gone`. Then close.
- **INVESTORID at 07:00:** still 404? (SRC-59).
- **05:30 health check:** no OPS-39 orphan line expected. The extraction row #2168 started 22:42 WIB; an orphan line would appear only if it were still `started` after 06:42.
- **12:00 newsletter:** the first scheduled edition with a working key. OPS-43 #243 needs 3 such runs, and the tracker its 7 editions.

### Risks
- **SRC-58:** a DNS server answering NXDOMAIN wrongly for a live regional host would skip it for that run. It is reported as `skipped`.

---

## Previous (superseded)

## From: SDE -> To: QA (verify), owner (SRC-47)
**Date:** 2026-10-06 (night)
**Read first:** `.10x/decisions/sde/p3-bug-burndown-2026-10-06.md`; EXPERIMENTS.md entries of 2026-10-06 (SRC-58, DBT-01/SYS-90).

### Ready for QA (evidence on each ticket)
- **SRC-58 #231:** watch PIKIRANRAKYAT's sitemap-phase time and the crawl_log notes (`did not load | gone | skipped`) at the next scheduled crawl.
- **OPS-39 #232:** the next 05:30 health check should send no crawl_log line (0 orphans after the cleanup).
- **DBT-01 #20.**
- **SYS-90 #255:** found while doing DBT-01.

### Owner
- **SRC-47 #157:** deferred 2026-09-25, to be re-read before OPS-19's first unattended run (it started 2026-09-26). Re-measured 2026-10-06 (see the ticket comment): keep it deferred, or schedule it?

### What to test
- Mutants `src58_*`, `ops39_*`, `sys90_*`, `dbt01_*` in `qa_mutation_runner.py` (21, all killed in a worktree).
- Integration: `test_crawl_log_orphans_live.py` and `test_sitemap_dto_dates_live.py`, which include the scripts' dry run, apply and restore.
- `scripts/experiments/probe_dead_branches.py` re-checks the dead-branch facts.

### Risks
- **SRC-58:** the DNS skip trusts NXDOMAIN only while the index host resolves. A DNS server that wrongly answers NXDOMAIN for a live regional host would skip it for that run. It is reported in the note ("skipped").
- **SYS-90:** the validator treats any int in 10000101-99991231 as a date. No other int should ever reach `timestamp`.

---

## Previous: From SDE -> To: QA (verify), owner (two decisions)
**Date:** 2026-10-05 (night)
**Read first:**
- `.10x/decisions/sde/newsletter-5min-edition.md`, section "QA's findings fixed".
- EXPERIMENTS.md, "2026-10-05 (night) — SDE fixes of QA's tracker #244 findings".

### Ready for QA (Done-when evidence on each ticket)
- SYS-86 #246, SYS-80 #236, SYS-87 #247, OPS-44 #248.
- DBT-56 #251, DBT-57 #252, DBT-58 #253, DBT-59 #254 (found here).
- SYS-88 #249: code, and the backfill applied 2026-10-06 05:59 (owner approved): 2,410 rows, the Done-when's query returns 0; undo with `--restore backups/sys88_headlines_20261006_055952.json`.

### Owner
1. **SumoPod prepaid balance ran out at ~23:00** (owner: not topped up). Top it up before 2026-10-06 12:00, or that newsletter has no summaries: headline lists, no edition, and "Edisi 5 menit tidak tersedia". The 21:00 extraction also stops at the first calls until it is topped up.
2. ~~Approve SYS-88's production write~~: approved and applied 2026-10-06 05:59.

### What to test
- Unit / integration suites; the mutants in `qa_mutation_runner.py` (`sys86_*`, `sys80_*`, `sys87_*`, `sys88_*`, `ops44_*`, `dbt5*`).
- Re-measure offline from the dumps:
  - `check_story_subjects.py --dir digests/preview/replay-v7 --dates 2026-10-03 2026-10-04`;
  - `probe_echo_guard.py --dir digests/preview/replay-v6 --dates ... --all-pairs`.
- v7's 09-24 is partial; 09-25 and 09-28 are invalid (budget).
- QA's own set (`scripts/experiments/qa_newsletter_244/`) passes 49/49. Two of QA's mutants in `qa_mutants_244.py` no longer match the code (`run_pdf_ok_always`, `run_message_skipped_on_fail`): `_deliver` changed for OPS-44. Equivalents are in `qa_mutation_runner.py` (`ops44_*`, `ops43_pdf_never_sent`).

### Risks
- **SYS-86 is exactly at its limit:** 1 wrong hide on 5 untuned days. The 7 scheduled editions are the real test.
- **SYS-80 demotion:** a related article the check cannot match (a spelling variant) loses its link and portal on the retry. This can lower a story's portal count, and so its rank in the edition.
- **Numbers held to `terkait`:** when the model wrongly marks a related article `tidak_terkait` and uses its number, the story can fall back. That happened to 2 stories on ~10 replayed days.

---

## Previous: From QA -> To: SDE (fixes), QA of 2026-10-06+ (scheduled runs), owner
**Date:** 2026-10-05 (night)
**Read first:**
- `.10x/reviews/2026-10-05-qa-report.md`;
- `.10x/decisions/qa/newsletter-5min-edition.md`;
- QA's test set and probes: `scripts/experiments/qa_newsletter_244/`.

### Verdicts
- **Closed:** SYS-81 #237, OPS-41 #238, SYS-84 #241, SYS-85 #245.
- **Sent back:** SYS-80 #236. The v5 re-render shows the "10 Saham" link and a FORU bullet under the Haji Isam headline (DB: the articles share no subject).
- **Held:** SYS-82 #239 (owner hand-check), SYS-83 #240 (owner phone read, scheduled run, SYS-86), OPS-42 #242 (owner phone), OPS-43 #243 (3 scheduled runs).

### For SDE, in order
1. **SYS-86 #246 (P2), echo guard.** Hiding distinct events breaks the "≤ 1 wrong hide" criterion. Re-measure on untuned days with `probe_echo_real.py`.
2. **SYS-80 #236.** Make the `terkait` outcome robust, or agree a scripted, measurable Done-when with the PM.
3. **SYS-87 #247, OPS-44 #248, SYS-88 #249 (P3).** Also the test gaps **DBT-56 #251, DBT-57 #252, DBT-58 #253**, each closed by killing its named mutant in `scripts/experiments/qa_newsletter_244/qa_mutants_244.py`. SYS-88's backfill needs the owner's approval for a production write.
- **SYS-89 #250** is an enhancement for the PM to scope.
- When fixed, these turn green: QA tests `TestSYS83EchoGuard` and `test_decimal_shift_is_a_different_number`.

### For QA, 2026-10-06 12:00 (first scheduled edition)
- **Files:** both files in `digests/`, `_edition` in the `newsletter_digests` row.
- **Hidden lines:** judge every `echoes_hidden` line (SYS-86).
- **Telegram order:** operator line, then the message, then `-ringkas.pdf`; no full digest. Quote `logs/scheduled_newsletter_*.log` on OPS-43.
- **Checks:** run `scripts/experiments/qa_newsletter_244/check_real.py` adapted to `digests/`. Compare with the previous day's edition for SYS-89.

### Risks
- **SYS-86:** a wrong hide silently removes a distinct story from the delivered edition. It stays in the archive.
- **Unreplayed outputs:** the editor's and the summarizer's judgements vary run to run. The scheduled editions are the first unreplayed output.

---

## Previous: From CTO (+ SDE build) -> To: QA — newsletter edition decisions
**Date:** 2026-10-05 (evening)
**Read first:** `.10x/decisions/cto/newsletter-5min-edition.md` (decisions, success criteria, review point); then the SDE handoff below.

- Owner-aligned: no non-finance quota; judul ask 10 / accept 12; the day's 6 largest stories always shown (top story or an untrimmable Sekilas line); a Sekilas line repeating a top story is hidden (`_edition.echoes_hidden`). Built in 5fe7859.
- QA success criteria (first 7 scheduled editions): <= 1,200 words; >= 95% summaries after the retry; >= 5 of the 6 largest stories shown each day; 0 events shown twice; review `echoes_hidden` (<= 1 wrong hide); newsletter cost <= $0.05/day. Review the decision after those 7 editions, or earlier if a criterion fails twice.

---

## Previous: From SDE -> To: QA (and the owner) — newsletter 5-minute edition
**Date:** 2026-10-05 (evening)
**Read first:** `.10x/decisions/sde/newsletter-5min-edition.md` (decisions, deviations, open items); EXPERIMENTS.md "2026-10-05 — SYS-82/SYS-83/OPS-42 replay"; tracker #244.

### Built (commits 654a81e, 5dacec7, a90067e, 81f7483)
`core/newsletter_copy.py` (SYS-81/84), `core/story_summary.py` (SYS-82/80), `core/newsletter_edition.py` (SYS-83), `core/newsletter_pdf.py` (OPS-41/42), `scripts/run_scheduled_newsletter.py` + `notify_telegram.send_html` (OPS-43), SOURCE_AUTHORITY key (SYS-85). Replay tool: `scripts/experiments/replay_newsletter_edition.py` (read-only DB, live LLM).

### Labelled `status: ready-for-qa` (Done-when evidence on each ticket)
SYS-80 #236, SYS-81 #237, OPS-41 #238, SYS-84 #241, OPS-42 #242 (Done-when changed by owner decision; owner phone read pending), OPS-43 #243 (needs three scheduled 12:00 runs), SYS-85 #245.

### Not labelled — targets missed, owner/PM decision on the ticket
- SYS-82 #239: first try 46-62% (target 90); after retry 96.7 / 100 / 92.7% (target 95). The model overshoots word limits by 1-3 words; most remaining fallbacks are a judul of 11-12 words. Options on the ticket.
- SYS-83 #240: coverage 4/6 on 09-28 (target 5); one event shown twice on 09-28 (Trump/Iran), one borderline on 10-03. Finance-first is prompt-only (5/8 non-finance on 10-04).

### What to test
- `tests/unit` (2,292 passed) and `tests/integration` (183 passed); the newsletter mutants (`sys8x_*`, `ops4x_*` in `scripts/experiments/qa_mutation_runner.py`).
- The first scheduled 12:00 run on this code (2026-10-06): both files in `digests/`, `_edition` in `newsletter_digests.categories`, Telegram = operator line + 60-second message + `-ringkas.pdf`; the full digest is NOT sent.
- `replay_newsletter_edition.py --check-only --date <d>` on the scheduled files: no English month, ISO date, source enum, telemetry; no PDF page starting on a link line.

### Risks
- ~130 LLM calls/day instead of ~103 (retries); ~$0.01/day.
- The phone PDF is 7 pages, not 6 (owner-accepted layout).

---

## Previous: From PM -> To: Architect / SDE (newsletter 5-minute edition)
**Date:** 2026-10-05
**Read first:** `.10x/decisions/product-manager/newsletter-5min-edition.md`; tracker #244.

### Requirements, in build order (each ticket's Done-when is the acceptance criterion)
1. SYS-81 #237 (bug P3): Indonesian, locale-independent dates. OPS-41 #238 (bug P3): PDF keeps a whole story per page.
2. SYS-82 #239 (P0): structured per-story summary (prompt in the ticket) + guards: JSON, word limits, number guard, retry then fallback. Fixes SYS-80 #236 (bug P2) via `terkait`.
3. SYS-84 #241 (P1): reader-facing copy table, outlet brand names, AI disclosure, degraded notice at the top.
4. SYS-83 #240 (P0): editor pass (prompt in the ticket), finance-first with >= 2 non-finance, 60-second block, Sekilas, <= 1,200 words, `digests/YYYY-MM-DD-ringkas.md`; full digest unchanged as archive.
5. OPS-42 #242 (P1): phone-first PDF of the edition. OPS-43 #243 (P1): Telegram message + edition PDF; the full digest is not sent.

### Constraints
- No schema change (edition stats under `_edition` in `newsletter_digests.categories`). Clustering (SYS-40/65/67) is out of scope.
- The replay on 2026-09-28 / 10-03 / 10-04 is part of SYS-82 and SYS-83's Done-when; log it in EXPERIMENTS.md. The owner hand-checks 20 stories and times one edition on the phone.
- Dev marks `status: ready-for-qa`; QA closes, and checks the tracker's success criteria on the first 3-7 scheduled editions.

---

## Previous: From QA (+ CTO/PM decisions, dev fixes) -> To: QA of the next days, and the owner
**Date:** 2026-10-04 (night)
**Report:** `.10x/reviews/2026-10-04-night-qa-report.md`; decisions `.10x/decisions/{cto,product-manager,qa}/night-2026-10-04-*.md`; ADR-004.

### Watch in the next 24 h (QA closes these when seen)
- **2026-10-05 05:30** health check; **07:00** crawl (first for SRC-57's 3rd run, SYS-64 day 2).
- **12:00 newsletter** (first scheduled): `newsletter_digests` row for 2026-10-04 replaces the stray partial row; Telegram line with `x/y summaries`; owner reads it (SYS-40, SYS-65). `scheduled_newsletter_*.log` for the first real run.
- **21:00 extraction** (first scheduled): Telegram line `n/m extracted ... pending a -> b`; `crawl_log` task `extract_knowledge`; non-finance topics now; cost per 1,000 ~$0.33; the 8 articles that failed on the old cap should extract (SYS-78). Close #125 and #136 on this evidence.
- Owner: confirm the two Telegram messages of the DB-liveness drill (21:16-21:18 WIB 10-04: "DOWN" then "RECOVERED"), then QA closes OPS-36 #209.

### Done since: SYS-73
The repair ran for every source on 2026-10-05 03:19-06:09 (see status.md); #223 is closed. QA: the nightly extraction re-extracts the 2,530 reset articles; if their entities look wrong, the backup rows are in `backups/sys73_<SOURCE>_*/rows.json`.

### Not done
SYS-74, SYS-41, SRC-34, SRC-47/42/40/39, SRC-58, OPS-39, DBT-01. Lower `KNOWLEDGE_DAILY_COST_LIMIT_USD` to 3 when the backlog is gone.

### Risks
- The extraction job loads the whole pipeline (~4 GB) at 21:00; it waits up to 90 min for a running crawl, else exits 2 (visible only in Task Scheduler).
- 4 workers have been tested at 4 with no 429; a per-minute 429 gets one wait-and-retry on DeepSeek, five failures in a row stop the run and say so.

---

## Handoff History
- 2026-10-06 (night) SDE -> QA/owner: P3 burn-down (SRC-58, OPS-39, DBT-01, SYS-90 ready-for-qa; SRC-47 re-measured for the owner) (this file, top).
- 2026-10-05 (night) SDE -> QA/owner: QA's #244 findings fixed; 8 ready-for-qa, SYS-88 backfill and the SumoPod top-up await the owner (this file, top).
- 2026-10-05 (night) QA -> SDE/QA/owner: tracker #244 verified; 4 closed, SYS-80 sent back, 4 held, 8 filed (this file, top).
- 2026-10-05 (evening) CTO -> QA: edition decisions built and replayed (this file, second).
- 2026-10-05 SDE -> QA/owner: newsletter 5-minute edition built and replayed (this file, top).
- 2026-10-05 PM -> Architect/SDE: newsletter 5-minute edition, tracker #244 (this file, top).
- 2026-10-04 night QA/CTO/PM -> QA: P1/P2 pass (this file).
- 2026-10-04 PM -> SDE: SYS-39 (extract all news on DeepSeek, peak guard). Picked up and built (see above).

- 2026-10-04 SDE -> QA (still pending QA): SYS-71 #219, SYS-72 #220, DBT-51 #221, DBT-52 #222 ready-for-qa, #216/#215/#204 re-labelled; #204 needs the 19:00 crawl; stray partial-day 2026-10-04 digest row awaits the owner. Full text: `decisions/sde/p1-p2-newsletter-fixes.md`, section "QA feedback fixed".
- 2026-10-04 QA -> SDE: fix SYS-71 first, then SYS-72, DBT-51, DBT-52; owner approved task=newsletter, SYS-67 as scoped, SYS-63 repair after SYS-72.

- 2026-10-04 planning -> SDE: P1/P2 fixes + newsletter (spec + ADR-001, ADR-002).
- 2026-10-04 brainstorming -> QA: verification of 9 ready-for-qa tickets (baseline done, see decisions/qa). QA pass is paused while dev work runs; scheduled-run evidence still pending.
- 2026-10-04 init-project -> first active role: state initialized.

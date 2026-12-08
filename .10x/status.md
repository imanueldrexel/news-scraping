## 2026-12-08: PM, SYS-298 and SYS-299 released
- [x] QA + Dev: `SYS-297 #610` PASS/closed (`7dcf7b0`, `E4 SEARCH VERDICT: FAIL`: Arm B LB `0.8825`, recall `0.9909`); `SYS-290 #602` PASS/closed (`dd92e1c`).
- [x] PM + Owner: released `SYS-298 #612` (P2, `status: ready-for-dev`, ledger `tickets/SYS-298.md`) ahead of `SYS-294 #607`; filed & released `SYS-299 #613` (E4 B', `status: ready-for-dev`, ledger `tickets/SYS-299.md`); updated tracker `#596`.
- [ ] Dev: `/implement-issue SYS-298` (#612, `$0`, unit tests only, keep `test_save_chunk_data.py`/`test_mark_attempted_wiring.py`/`test_sys293_acceptance.py` green) and `/implement-issue SYS-299` (#613, E4 B', `<= $0.25` `eval:`, fresh disjoint Nov draw, avoid `07:00`/`19:00` crawls and `21:00` nightly).
- [ ] QA: `/qa-issue SYS-293` (#606, round 2 B1 `#611` + `12-08 07:00` crawl AC5); `OPS-65 #595` due today (`12-08`); `SYS-135 #312` check due `12-08`.
## 2026-12-07 (night): PM, SYS-292/295/296 PASS; SYS-293 and SYS-297 released
- [x] QA + Dev: `SYS-292 #605` (P1-b, `f8b771e`), `SYS-295 #608` (E4 `FAIL`, `1650455`), and `SYS-296 #609` (E5 `FIXED`, `e1c4a3f`) PASS/closed.
- [x] PM + Owner: released `SYS-293 #606` (P1-c, `status: ready-for-dev`, ledger `tickets/SYS-293.md`); filed & released `SYS-297 #610` (E4 method search, `status: ready-for-dev`, ledger `tickets/SYS-297.md`); updated tracker `#596`.
- [x] Dev: `/implement-issue SYS-293` (#606, P1-c, `$0`, run `tests/unit` + `tests/integration`, backup + owner approval before prod migration) and `/implement-issue SYS-297` (#610, E4 method search, `<= $0.25` `eval:` reusing `e4_dev_cache.jsonl`, no panel run across `21:00 WIB`).
- [x] QA: `SYS-290 #602` closable right after tonight's `21:00 WIB` nightly `timeline` run finishes; `OPS-65 #595` after `12-08 05:30` health check; `SYS-135 #312` check due `12-08`.
## 2026-12-08 01:15 WIB: CTO + Architect, SYS-293 prod migration applied
- [x] Dev: SYS-293 round 2 (B1 #611) fixed in `f32f6e9`, back to `status: ready-for-qa`.
- [x] CTO + Architect + Owner: backup `newsaggregator_20261207T180809Z.dump` (1245.6 MB), then `migrate_chunk_index_queue.sql` applied to prod at 01:11 WIB; post-state clean; undo SQL in `tickets/SYS-293.md`.
- [x] Architect: filed SYS-298 #612 (P2: the crawl drains the whole queue inline).
- [ ] QA: SYS-293 round 2 (B1), and AC5 on the 12-08 07:00 crawl (queue 0, Qdrant points, no reconcile-failure note).

## 2026-12-07 (later): PM, SYS-291 + OPS-67 PASS; SYS-292 released, E4/E5 filed
- [x] QA + Dev: `SYS-291 #603` (T2, `7b68445`) and `OPS-67 #604` (P1-a, `31241d7`) PASS/closed.
- [x] PM + Owner: released `SYS-292 #605` (P1-b, `status: ready-for-dev`, ledger `tickets/SYS-292.md`); filed `SYS-295 #608` (E4) and `SYS-296 #609` (E5) unreleased; updated tracker `#596`.
- [x] Dev: `/implement-issue SYS-292` (#605, `$0`, add `qdrant-client` + regenerate `requirements.txt`, isolated test collections only).
- [x] Owner (optional parallel): release `SYS-295 #608` (E4, `<= $0.50`) and/or `SYS-296 #609` (E5, `$0` SQL) beside `SYS-292`.
- [ ] QA: `OPS-65 #595` due today (`held --check`); `SYS-290 #602` waits on tonight's `21:00 WIB` timeline run.
## 2026-12-07: PM, T2 + ADR-040 Phase 1 filed; SYS-291 and OPS-67 released
- [x] PM: `crawl_log` row 9620 (12-07 07:00 WIB) confirmed `peak_total_gb=34.35` (`> 25.1 GB`). Filed `SYS-291 #603` (T2), `OPS-67 #604` (P1-a), `SYS-292 #605` (P1-b), `SYS-293 #606` (P1-c), `SYS-294 #607` (P1-d); updated tracker #596.
- [x] Owner: released `SYS-291 #603` (T2) and `OPS-67 #604` (P1-a) (`status: ready-for-dev`, ledgers `tickets/SYS-291.md`, `tickets/OPS-67.md`). QA queue: 0 awaiting review (6 `qa-held`).
- [x] Dev: `/implement-issue SYS-291` (first; confirm SumoPod `$0.50` balance, no panel run across `21:00 WIB`) and `/implement-issue OPS-67` beside it ($0 infra; no live drill during `07:00`/`19:00` crawl windows). `SYS-292..294` remain unreleased until T2.
- [ ] QA: `OPS-65 #595` due today (`held --check`); `SYS-290 #602` waits on tonight's `21:00 WIB` timeline run.
## 2026-12-07: Architect, crawl worker memory (owner hypothesis: parallelism)
- [x] Architect: 22.46 GB is one process with 20 shared-heap threads; ~13 GB resident, ~9 GB unexplained; "20 copies" ruled out (`.10x/decisions/architect/rag-vector-store.md` amendment 2026-12-07). ADR-040 plan unchanged.
- [ ] Architect: read `reports/crawl_memory_timeseries_2026-12-07.csv` against the 12-07 07:00 crawl log; fill in the EXPERIMENTS result (transient / ratchet / resident) and name the interim lever.
## 2026-12-07: PM, ADR-040 Phase 1 go (interleaved with T2)
- [x] PM: trigger read on prod: `crawl_memory` 9476 peak 36.24 / 25.1 GB (MET); SYS-284 AC5 run 1/3 (row 9535). The held ACs do not gate Phase 1 (`.10x/decisions/product-manager/rag-vector-store.md` 2026-12-07).
- [x] Owner: Phase 1 interleaved: SYS-289 -> T2 with P1-a beside -> P1-b..d -> P2.
- [x] PM: after the 12-07 07:00 `crawl_memory` row shows > 25.1 GB, `/write-ticket` T2 and P1-a..d (P1-a gets the `.wslconfig` room AC; P1-d gets the lock/window refusal); check off tracker #596. Under 25.1 GB: stop and ask the owner.
- [x] Dev: OPS-66 #601 PASS/closed (`15d2994`). SYS-289 #600 is the next dev ticket.
## 2026-12-06: PM, QA queue flow
- [x] PM: OPS-66 #601 filed (`status: qa-held`; the cap counts awaiting review only). Owner agreed.
- [x] Dev: SYS-285 #594 built (`e3feb26`), ready-for-qa.
- [x] Dev: SYS-285 prod migration (08:36) + work_mem 64MB (owner option 1): AC4 367.5/370.6 ms, AC5 16/16; ready-for-qa (`d01cc13`). QA PASS/closed (`c766cce`).
- [x] Owner: released SYS-278 #586 (`status: ready-for-dev`, ledger `tickets/SYS-278.md`, using frozen Arm B' from SYS-287).
- [x] SDE + QA: SYS-278 #586 QA PASS/closed (`f34550c`; `KEEP ['SUSPENSI/UMA']` at LB 0.9527).
- [x] Owner: released OPS-66 #601 and SYS-289 #600 (`status: ready-for-dev`, ledgers `tickets/OPS-66.md`, `tickets/SYS-289.md`).
- [ ] Dev order: 1. `/implement-issue OPS-66` ($0, clears the 5 HELD tickets off the cap) -> 2. `/implement-issue SYS-289` (<= $2.00 `eval:`; check SumoPod balance; no panel run across 21:00 WIB).
## 2026-12-05: Architect, SYS-286 AC5 decided
- [x] Architect: AC5 assessment. Arm B is 3/150, LB 0.951; T2 pass odds ~0.69 as-is against ~0.94 at 1/150 (`.10x/decisions/architect/ticker-news.md` amendment 2026-12-05 later).
- [x] Owner: one bounded tightening round B' (list-headline demotion, verifier unchanged, fresh disjoint Nov draw), then the better of B/B' is frozen for T2, with no second round.
- [x] PM: B' filed as SYS-287 #598 (not released).
- [ ] Owner: release SYS-287. Dev: `/implement-issue SYS-287`; then PM files T2.
## 2026-12-05: PM, ticker method search filed
- [x] PM: SYS-286 #597 filed (not released); T2 held-out AC (n = 300) recorded in `.10x/decisions/product-manager/ticker-news.md`; SYS-278 #586 noted as held.
- [x] SYS-283 #592 is ready-for-qa (QA queue 5 of 6).
- [x] Owner: released SYS-286 #597 (`status: ready-for-dev`, ledger `tickets/SYS-286.md`).
- [x] Owner: released SYS-284 #593 and OPS-65 #595 (`status: ready-for-dev`, ledgers `tickets/SYS-284.md`, `tickets/OPS-65.md`). SYS-285 #594 stays unreleased.
- [ ] SDE: `/implement-issue SYS-286`, `/implement-issue SYS-284`, `/implement-issue OPS-65` (QA queue 4 of 6: two more fit before the cap).
## 2026-12-05: CTO + architect, ADR-040 review
- [x] Architect: draft 4 reviewed against the code; 9 changes (`.10x/decisions/architect/rag-vector-store.md`). Live web commit 16.64 GB, free RAM 12.93/31.37 GB.
- [x] CTO: approve re-sequenced: Phase 0 now, Phases 1-2 by memory trigger, Phase 3 split (`.10x/decisions/cto/rag-vector-store.md`).
- [x] Owner: approved the 9 changes, Phase 0 now, the memory trigger, the Phase 3 split.
- [x] Architect: ADR-040 draft 5 written (accepted); ticket outline in `.10x/decisions/architect/rag-vector-store.md`.
- [x] PM: tracker #596; SYS-284 #593, SYS-285 #594, OPS-65 #595 filed (not released); SYS-41 #127 cross-linked (`.10x/decisions/product-manager/rag-vector-store.md`).
- [ ] Owner: read draft 5; release SYS-284/285/OPS-65 when wanted.
## 2026-12-05: PM, what the dev takes next
- [x] PM: nothing `ready-for-dev`; QA queue 4, all HELD. Recommended SYS-283 #592 now; ticker method-search ticket next (to be filed); SYS-278 held until the arm is picked (`.10x/decisions/product-manager/backlog-priorities-2026-12-05.md`).
- [ ] Owner: release SYS-283 #592; approve filing the method-search ticket.
## 2026-12-05: QA round 0 + architect, SYS-277 AC5 assessment
- [x] QA: SRC-79 #587 HELD (AC3 polls 12-07/12-08, AC4 after the 12-09 19:00 crawl); SYS-277 #585 HELD (AC5 owner). AC1-AC4 verified, 14/14 mutants killed.
- [x] Architect: E1 FAIL sized ($0). Demotion-only rules cannot pass (in-sample stack: LB 0.9405, recall 0.7069). Options A/B/C in `.10x/decisions/architect/ticker-news.md` (amendment 2026-12-05); B preferred (rules + out-of-family verifier on the ambiguous band, fail-closed).
- [x] Owner: AC5 on #585 = arms A + B, B preferred (LLM verifier in the alert path accepted for B, fail-closed); held-out n = 300.
- [ ] PM (after the owner's pick): a method-search ticket (dev arms, <= $3) and T2's held-out confirm; SYS-278 release.
## 2026-12-04 (late): owner released SYS-277 and SRC-79
- [x] Owner: SYS-277 #585 and SRC-79 #587 `status: ready-for-dev`; ledgers `tickets/SYS-277.md`, `tickets/SRC-79.md`. QA queue 3 (SYS-135, SYS-259, SYS-263).
- [ ] SDE: `/implement-issue SRC-79` (AC1/AC2, then schedule the poll for 12-07/12-08) and `/implement-issue SYS-277` (<= $1; check SumoPod balance first).
- [ ] SYS-278 #586: not released until SYS-277 AC1 lands.

## 2026-12-04 (night): architect, SYS-276 AC5 recommendation
- [x] QA: OPS-64 #583 PASS/closed; SYS-276 #584 HELD on AC5 only (E2 FAIL, 53.50%).
- [x] Architect: E2 follow-up probe ($0). INVESTORID and EMITENNEWS are undated, not slow (page time p90 8.0/9.4 and 6.7/15.4 min). WARTAEKONOMI's homepage lists within minutes. Recommendation in `.10x/decisions/architect/ticker-news.md` (2026-12-04).
- [x] Owner: AC5 on #584 = architect's pick (recorded on #584 by PM). Pick: INVESTORID and EMITENNEWS keep their sitemaps (instant-eligible); WARTAEKONOMI gets a faster index (homepage listing), digest-only until a 2-day poll passes. No 2-hour promise.
- [x] PM: SRC-79 #587 filed (E2b WARTAEKONOMI homepage, 2-day poll, $0); T3 page-`published_at` requirement recorded in `.10x/decisions/product-manager/ticker-news.md`.
- [x] QA: SYS-276 #584 PASS/closed (75d6214); SRC-75/76/77 PASS/closed.
- [x] Owner: released SRC-79 #587 and SYS-277 #585 (QA queue now 3).

## 2026-12-04 (evening): owner released OPS-64 and SYS-276
- [x] Owner: OPS-64 #583 and SYS-276 #584 `status: ready-for-dev`; ledgers `tickets/OPS-64.md`, `tickets/SYS-276.md` (release over the QA cap of 6 is the owner's call).
- [ ] SDE: `/implement-issue OPS-64`, `/implement-issue SYS-276` ($0, read-only).

## 2026-12-04 (later): PM, ticker-news gate tickets filed
- [x] PM: SYS-276 #584 (E2), SYS-277 #585 (E1), SYS-278 #586 (E1b) filed in bounded form (`.10x/decisions/product-manager/ticker-news.md`).
- [ ] Owner: release order (PM: SYS-276 -> SYS-277 -> SYS-278) once the QA queue drops below 6.

## 2026-12-04: PM, what's next for dev
- [x] PM: nothing `ready-for-dev`; QA queue 6 (cap), all HELD (SRC-75/76/77 on the 19:00 crawl, SYS-259 nights, SYS-135 ~12-08, SYS-263 owner balance) (`.10x/decisions/product-manager/backlog-priorities-2026-12-04.md`).
- [ ] Owner: SumoPod balance for SYS-263 AC4; release OPS-64 #583 and/or approve ticker-news E2/E1 gate tickets.
- [ ] PM (on approval): file the E2 write-up and E1 gate tickets.

## 2026-12-03 (late): PM, SRC-74 and SRC-78 released
- [x] QA: SRC-73 #571 HELD on AC4 (19:00 crawl); AC1-AC3 verified (2013edf).
- [x] Owner: SRC-74 #572 and SRC-78 #579 released (`ready-for-dev`, ledgers created).
- [ ] SDE: `/implement-issue SRC-74`, then `/implement-issue SRC-78` (land after the 12-03 19:00 crawl; AC3 sample first).
- [ ] QA: SRC-73 AC4 after the 19:00 crawl.

## 2026-12-03 (late): SRC-72 closed as a flap
- [x] SDE: SRC-72 AC1 probe + EXPERIMENTS entry (6e04c76); QA HELD on AC3 (8d25447).
- [x] Owner: AC3 "close as a flap"; QA round 1 PASS, #570 closed. QA queue 3 (SYS-259, SYS-235, SYS-135).

## 2026-12-03 (later): PM, next dev ticket
- [x] QA: DBT-88 #576 PASS/closed; SYS-259 #549 re-check HELD (AC4: 3 clean nights from the 12-03 nightly, on 1bc5bc3).
- [x] PM: dev next = SYS-273 #578 (`ready-for-dev`); QA queue 3 (SYS-259, SYS-235, SYS-135), under the cap of 6.
- [ ] SDE: `/implement-issue SYS-273` (dev B, <= $1.50, `eval:` usage); no run across the 21:00 nightly.
- [x] Owner: SRC-72 #570 released (`ready-for-dev`, ledger created); 403 already cleared on 12-02.
- [ ] SDE: `/implement-issue SRC-72` (AC1 probe + EXPERIMENTS entry; quote crawl_log 8868/8923 for AC2).

## 2026-12-02 (midday): SDE, SYS-271 built and handed to QA

## 2026-12-03: PM, SYS-273 filed; obsolete timeline tickets noted for QA
- [x] PM: SYS-273 #578 filed + `ready-for-dev` (ledger `tickets/SYS-273.md`).
- [x] PM: obsolete notes on SYS-266 #558, SYS-270 #562, SYS-272 #566 (issue comments + ledgers); SYS-271 #565 AC5 answer noted.
- [x] QA: #558/#562/#566 closed not planned; SYS-271 #565 closed on owner instruction (AC2/AC3 FAIL, AC5 stay on DeepSeek).
- [ ] Dev: #577 (SYS-259 round 2, nightly judge opt-in) then SYS-273.

## 2026-12-03: architect, case-unit research reviewed
- [x] Architect: A approved with one addition, a fragmentation measure (under-merge) next to purity; a case-level pair prompt arm only if fragmentation is material (`.10x/decisions/architect/entity-timeline.md`).
- [ ] Owner: confirm amended A; then PM files one research ticket (purity + fragmentation, est. ~$1-1.5 incl. a cold formation of the fresh draw; ~$2.5 with the prompt arm).

## 2026-12-03: PM, Linimasa row unit decided
- [x] Owner: row = one case, cut at 7 days (existing SPAN_DAYS/GAP_HOURS); no linking in v1 (`.10x/decisions/product-manager/entity-timeline.md`).
- [ ] Owner: approve the case-guide research ticket, then the SYS-260 AC4 rulebook swap.
- [ ] Hold (not close): SYS-266, SYS-269/270/271/272 (only needed under the happening unit).
- [x] SDE: SYS-271 #565 `status: ready-for-qa` (5235f3f). Verify exit 0; `tests/unit` 5030 passed. AC1/AC4 pass; **AC2/AC3 FAIL** (GLM mixes 35/150 of DeepSeek's `different`; purity 0.720 vs 0.785).
- [x] SDE: DBT-88 #576 filed (production `event_card.medoid` O(n^2 d); not started, not released).
- [ ] Owner: AC5 (do not switch the pair judge to GLM on this evidence; new research or stay on DeepSeek). SYS-270 AC5 waits on SYS-271 AC4 WITHIN, which holds on cost but not on quality.
- [ ] QA: `/qa-issue SYS-271`.
- [x] SDE: explainer page of the mention-level design (SYS-269/270 results, two real moments, cost) published as a private artifact "Mention-level moments"; source `reports/mention_level_design.html` (untracked).

## 2026-12-02 (later): PM, three scraper tickets filed from the health report
- [x] PM: SRC-69 #567 (LIPUTAN6), SRC-70 #568 (MERDEKA), SRC-71 #569 (TIRTO) filed, not released (`.10x/decisions/product-manager/scraper-health-2026-12-02.md`).
- [x] PM: SRC-72 #570 (PIKIRANRAKYAT 403, P2) filed at the owner's request, not released.
- [ ] Owner: release order (dev is on SYS-271); SRC-72's AC2 needs the next two crawls (07:00 and 19:00 on 12-02 at the earliest).
- [x] QA: SYS-267 #559 PASS/closed (a8cd483).

## 2026-12-02: PM, SYS-267 released
- [x] PM: SYS-267 #559 `status: ready-for-dev`, ledger `tickets/SYS-267.md`, ADR-039 accepted.
- [ ] SDE: `/implement-issue SYS-267` (P2, web lane; after SYS-269 round 2 if dev is single-threaded).

## 2026-12-01 (night): CTO, SYS-269 ACs changed (owner)
- [x] QA r1 SYS-269 #561 BLOCKED (4d0c1c5): B1 #563 (AC1 verbatim), B2 #564 (Verify crash, concurrent runs).
- [x] Owner via CTO: AC1/AC2 reported, not gated (ledger `AC1/AC2 changed (owner, 2026-12-01)`).
- [ ] SDE: fix #564; Verify exit follows changed ACs; `status: ready-for-qa`.
- [ ] QA: SYS-269 round 2 (B1 against changed AC1, B2).

## 2026-12-01 (evening): PM, SYS-268 closed
- [x] QA: SYS-268 #560 PASS/closed (e7ffb37); owner's AC3 answer = SYS-269 #561 filed.
- [ ] SDE: SYS-269 #561 in progress (`timeline_r14_mentions.py`, dev A tuning, then dev B once).
- [ ] PM: when SYS-270 is written, add the "pure moments stay whole" AC (EXPERIMENTS 2026-12-01 re-score).
- [ ] Owner (optional): cap 3 at 200 on a fresh seed (~$0.03), not filed.

## 2026-12-01 (later): PM, SYS-260 AC4 fix chosen (owner)
- [x] SYS-265 #557 QA PASS (568147a): rising-entities probe + ADR-039; build ticket not filed yet.
- [x] Owner: SYS-260 fix = cap moment size at 4, measured first.
- [x] PM: filed SYS-266 #558 (`status: ready-for-dev`, ledger `tickets/SYS-266.md`); comment on #550.
- [ ] SDE: `/implement-issue SYS-266` (timeline_r12_size_cap.py, <= $1); then SYS-260 amended by the owner if AC2 passes.
- [ ] QA: SYS-235 AC3 after 2026-12-01 19:33 UTC; SYS-259 AC4 (earliest 12-03); SYS-135 AC4 (~12-08).
- [x] PM: filed SYS-267 #559 (rising list build, not released; owner releases when dev has room).
- [ ] PM later: ticker-news T1 after E2 is read (12-02).

## 2026-12-01: PM, owner released OPS-38 and #539
- [x] PM: OPS-38 #212 and #539 `status: ready-for-dev`; `tickets/OPS-38.md` created.
- [x] Owner: #539 closed directly (fix aa7dd72 verified by QA check 3).
- [ ] SDE: OPS-38 (evidence + Verify, then ready-for-qa) after SYS-260.

## 2026-12-01 (early): PM, SYS-260 in dev
- [x] Owner: SYS-260 #550 is in dev (red d7db27b, impl ccc1c85).
- [x] QA: SRC-68 #556 PASS/closed (56320cc).
- [x] PM: closed finished trackers #25, #56, #244, #272 (owner request); #336 and #315 stay open.
- [ ] SDE: finish SYS-260, evidence per AC, `status: ready-for-qa`.
- [ ] QA: SYS-255 #542 round 1; close #539; SYS-235 AC3 after 2026-12-01 19:33 UTC; SYS-259 AC4 (earliest 2026-12-03); SYS-135 AC4 (~12-08).
- [ ] Later: OPS-38 #212 evidence + ready-for-qa when the queue has room.

## 2026-11-30 (night): PM, next tickets after the QA round
- [x] QA: SYS-264, SRC-66, OPS-62, SRC-67 PASS/closed; SRC-66 apply done (crawl_log 8675); DETIK mention mismatch 0.
- [x] Owner: SRC-68 tonight, then SYS-260 (skip lifted).
- [x] PM: SRC-68 #556 `status: ready-for-dev`, `tickets/SRC-68.md` created.
- [ ] SDE: `/implement-issue SRC-68` tonight (before the 07:00 crawl), then `/implement-issue SYS-260`.
- [ ] QA: SYS-259 AC4 (earliest 2026-12-03); SYS-255 #542 round 1; SYS-235 AC3 after 2026-12-01 19:33 UTC.

## 2026-11-30 (evening): PM, dev queue while SYS-259 AC4 is HELD
- [x] PM: dev queue answered: ready-for-qa is 3 of the 6 cap; owner **skips SYS-260 #550** for now (stays `ready-for-dev`, not started), accepts the rest.
- [x] PM: labelled `status: ready-for-dev` and ran `ticket.py init`: SYS-264 #554, SRC-66 #547, OPS-62 #538.
- [ ] SDE order: SYS-235 defect #539 (qa-failed, blocker; title-case initials) -> SYS-264 #554 (P2) -> SRC-66 #547 (P2) -> OPS-62 #538 (P3).
- [ ] Not for dev: SYS-261..263 (strict order), DBT-87 #548 (venv upgrade, quiet window).
- [ ] QA: SYS-259 AC4 after 3 nights (earliest 2026-12-03); SYS-255 #542, SYS-247 #532.

## 2026-11-30 (afternoon): CTO, SYS-259 smoke run on production
- [x] Owner aligned: run `build_timeline.py` once now instead of waiting for the night.
- [x] Run: exit 0, 45 s, 3,150 articles / 3,098 groups / 1,995 atoms, 0 `timeline:` usage (crawl_log 8618, not an AC4 night).
- [ ] Tonight 21:00: first AC4 night; first production-scale encode (peak memory unmeasured).

## 2026-11-30 (PM status check): SYS-260 released early (owner)
- [x] QA: SYS-259 #549 round 1 HELD (AC4: 3 nights); AC1-AC3 pass.
- [x] Owner: option A: migrate production tonight + release SYS-260 now (start-only waiver).
- [x] PM: SYS-260 #550 `status: ready-for-dev`, waiver comment on the issue; `migrate.py --dry-run` on prod: 1 pending (`migrate_entity_timeline.sql`).
- [x] Backup `newsaggregator_20261130T054516Z.dump` (1,076.6 MB, --check OK) + `migrate.py` applied `migrate_entity_timeline.sql` on `newsaggregator` (2026-11-30 12:47 WIB, at the owner's request); four tables present, empty; 26/26 recorded. First timeline night: 21:00 tonight.
- [ ] SDE: `/implement-issue SYS-260`.
- [ ] QA: SYS-259 AC4 after 3 consecutive nights (earliest 2026-12-03); SYS-255 #542, SYS-247 #532 round 1.

## 2026-11-30 (later): CTO + architect + PM, ADR-037 revision 2 researched
- [x] Checked the owner's revision 2 against the corpus (probe_tier_rules.py), Wilson math, an RSS probe and the web; verdicts V1-V7 in ADR-037; EXPERIMENTS.md 2026-11-30.
- [x] Accepted: Tier L refinement (+ recap rule), RSS where verified, p95 SLO, 2% target. Declined: badge-over-F precedence. Corrected: E1b n=150 (INSIDER dropped), E3 bar, R1 competitor facts.
- [x] Owner confirmed V2; V5 and E2 noted (2026-11-30).
- [x] Owner's revision 3 compared with the accepted ADR-037 (CTO + architect): V8-V12 recorded; E4 0.90/0.70 by owner decision; SUSPENSI/UMA scope set.
- [ ] E2 runs today and tomorrow from 06:30 (Task Scheduler).

## 2026-11-29 (night): CTO + architect, ticker-news feasibility and design
- [x] Deep research: `reports/Ticker news feasibility Indonesia.md` (regulation, data rights, payments, competitors/market, channels/hosting).
- [x] Measurements (EXPERIMENTS.md 2026-11-29, 1/4-4/4):
  - LLM ticker links are mentions;
  - 68-103 headline-anchored articles/day;
  - 49% of movers have no news;
  - ~20 h lag today;
  - a listing pass costs 10-25 s.
- [x] Owner: D1 price-free v1; D2 Stars + web checkout.
- [x] Filed SRC-66 #547 (DETIK labels WIB as +00:00; P2).
- [x] Wrote `cto/ticker-news.md`, `architect/ticker-news.md`, ADR-037 (proposed).
- [x] Owner 2026-11-30: ADR-037 accepted in a revised form; A1 Python 3.9 (filed DBT-87 #548); A2 no crawl reuse; E2 approved to run now.
- [x] E2 scheduled: Task Scheduler, 2026-11-30 and 2026-12-01, 06:30-20:00 WIB.
- [ ] After E2: log the result in EXPERIMENTS.md and compare it with the gate (listing lag p90 <= 30 min).
- [ ] PM: file T1 (research E1 incl. recall + badges, E5) with /write-ticket; T2-T10 wait for the gates and the timeline lane.

## 2026-11-29 (late): PM, owner interview on a revenue feature
- [x] PM: interviewed the owner (11 questions); aligned on `ticker-news` scope B (`.10x/decisions/product-manager/ticker-news.md`).
- [x] PM: measured November ticker coverage (733 tickers with >= 1 linked article, ~325/day); logged in EXPERIMENTS.md.
- [ ] CTO + architect: design the ticker-news lane (precision gate experiment first, then hourly crawl, why-it-moved post, watchlist bot).
- [ ] PM: file the gate experiment ticket after the design; build tickets only after the gate passes.
- [ ] Owner: price point, payment provider/entity, product name (before the paid launch).
- Sequencing (owner): the entity-timeline lane goes first; ticker-news dev starts after it.

## 2026-11-29 (late night): PM + CTO + architect, entity timeline after SYS-255
- [x] SDE: SYS-255 #542 ready-for-qa (b539ce5): E1 = KILL for the v1 rule (12/13 mixed, 74/87 pure frame-split), $0.08.
- [x] PM: $0 recount on the cached frames (pair-level conflict 68% in pure moments); logged in EXPERIMENTS.md.
- [x] Owner: SYS-255 AC5 = option B (comment on #542).
- [x] PM: filed SYS-256 #544 (E3 floor price), SYS-257 #545 (dev draw B), SYS-258 #546 (E1b), `status: ready-for-dev`; design in `architect/entity-timeline.md`.
- [ ] QA: SYS-254 and SYS-255 round 1 (SYS-255 AC5 answered).
- [ ] SDE: SYS-257, SYS-256, OPS-63 (any order), then SYS-258. Cap 6 ready-for-qa.
- [ ] Owner: may veto SYS-258's proposed bars (mixed LB >= 0.50, pure UB <= 0.20) before it starts.
- [ ] PM: draft 0 (floor v0 build) filed after SYS-256's EXPERIMENTS entry and SYS-133 QA pass.

## 2026-11-29 (night): PM + CTO + architect, entity timeline after SYS-254
- [x] SDE: SYS-254 #541 ready-for-qa (bb1dbee): purity 87/100 FAIL, labels 115/118 FAIL, calibration/date PASS.
- [x] Deep research: `reports/Entity timeline moment purity rethink.md` (the moment unit is the problem; the gate cut is 95/100; the panel's false-fail rate on real moments is unmeasured).
- [x] Owner: SYS-254 AC5 = frame unit + E1/E2 (comment on #541).
- [x] PM: filed SYS-255 #542 (E1) and OPS-63 #543 (E2), `status: ready-for-dev`.
- [ ] QA: SYS-254 round 1.
- [ ] SDE: SYS-255 and OPS-63 (either order; each <= $1 eval).
- [ ] Architect: update the ADR-036 text when E1 reports.

## 2026-11-29 (later): PM + CTO, SYS-252 AC4
- [x] SYS-252 #537 dev r1 done: purity 87/100 FAIL (LB 0.805), label_support 117/118 PASS, calibration/date PASS.
- [x] PM+CTO: root cause = merge prompt looser than the panel's purity rubric; AC4 recommendation = iterate (round 3), no held-out run.
- [x] Owner: SYS-252 AC4 = iterate, option A (comment on #537).
- [x] PM: filed SYS-254 #541 (`status: ready-for-dev`).
- [ ] QA: SYS-252 round 1 (AC4 answered).
- [ ] SDE: SYS-254 #541 (`/implement-issue SYS-254`).

## 2026-11-29: PM + CTO, entity timeline after SYS-249
- [x] SYS-249 #534 ready-for-qa (dev FAIL, valid measurement); owner AC4: iterate round 2 (comment on #534).
- [x] PM: filed SYS-250 #535 (central-only, bug P2), SYS-251 #536 (label pre-check, bug P3), SYS-252 #537 (round 2, needs both).
- [ ] QA: SYS-249 round 1.
- [ ] SDE: SYS-250 and SYS-251 (any order), then SYS-252. Cap 6 ready-for-qa.

## 2026-11-25 (later): PM status check, lane A -- ship /entitas first (owner)
- [x] Dev run: OPS-59, SYS-242, OPS-60, SYS-239 ready-for-qa (queue 5 with SYS-135). SYS-240 R1 done (minhash chosen, 84/100 pure); R2 killed for low memory (~470 judge answers cached); R3 not run.
- [x] Owner: lane A. SYS-234 #507 and SYS-235 #508 released (`status: ready-for-dev`).
- [ ] QA: OPS-59 #526, SYS-242 #524, OPS-60 #527, SYS-239 #519.
- [ ] SDE: SYS-234 #507, then SYS-133 round 2 (#510, AC5 cold on the v2 rail), then SYS-235 #508. Stop at 6 ready-for-qa.
- [ ] SDE (when memory allows): rerun SYS-240 R2 (resumes from the cache) and R3, then SYS-241.
- [ ] Owner: cleanup of the 1,855 existing initials-only PERSON entities (separate decision); SYS-232/233 before the timeline build lane.

## 2026-11-25: PM status check, OPS-59 released (owner)
- [x] QA 11-25: SYS-227, SYS-228, OPS-57, SYS-238, SYS-243 PASS (closed). SYS-135 HELD on AC4 (~2026-12-08). Queue: 1.
- [x] Owner: OPS-59 #526 released (`status: ready-for-dev`), before SYS-240. SYS-232/233/235 kept unreleased.
- [x] Owner: dev draw frozen; OPS-60 #527 (R0 script refuses to overwrite `dev_entities.json`, `--out` for scratch runs) filed and released.
- [ ] SDE: SYS-242 #524, SYS-239 #519, OPS-59 #526, OPS-60 #527 (any order), then SYS-240 #520, then SYS-241 #521. Stop at 6 ready-for-qa.
- [ ] Owner: release SYS-232/233/235 before the timeline build lane is filed; SYS-234 #507 still unreleased (SYS-133 r2 waits on it).

## 2026-11-24 (night): PM status check, SYS-242 released (owner)
- [x] Closed today: SYS-225, OPS-55, OPS-56, OPS-58, SYS-236, SYS-237. QA queue 3 (SYS-227/228/135, all HELD on runs).
- [x] Owner: SYS-242 #524 released (`status: ready-for-dev`); before SYS-240 runs.
- [ ] SDE tonight: OPS-57 #515, SYS-238 #518, SYS-239 #519, SYS-242 #524 (stop when the ready-for-qa queue reaches 6). SYS-240/241 after those land.
- [ ] PM: SYS-232/233/235 (entity bugs) get a slot before the timeline build lane is filed (no bug carryover).

## 2026-11-24 (evening): CTO, SYS-225 AC4 after gate 1 failed (owner decided D6)
- [x] QA: SYS-225 not run (status was needs-decision). Gate 1 failed (merge task agreement 0.889, kappa 0.418, recall 9/13).
- [x] Owner: D6 approved. SYS-225 AC4 = undo the 3 known-wrong merges (`--undo-merged`, D3 gates 3-6), ready-for-dev; OPS-58 #523 constructed merge anchors filed, ready-for-dev.
- [ ] SDE: SYS-225 `--undo-merged` + prod run (backup, dry run posted, outside 21:00, AC5); then OPS-58 before any batch 2 ticket.

## 2026-11-24 (later): CTO + architect, entity timeline design (proposed)
- [x] Research 2 (current practice 2024-2026): `reports/Entity timeline current practice.md`. It overturns report 1's clustering core: the judge decides merges, atoms are complete linkage.
- [x] Owner: one moment per real-world occurrence; `TIMELINE_DAILY_COST_LIMIT_USD` 0.50 + $10 one-off history.
- [x] Design: `.10x/decisions/architect/entity-timeline.md`, ADR-036 (proposed), `.10x/decisions/cto/entity-timeline.md`. Measured: extraction $1.45/day of 1.50; 7,142 entities >= 20 mentions; Prabowo 243/day.
- [x] Owner: ADR-036 amended. Moments are formed hierarchically: the tree proposes each parent merge, the judge approves it; parents = moments, atoms = angles. The top-k + medoid method becomes R4's comparison arm.
- [x] External review (`adr_036_architecture_review_r4_evaluation_protocol.md`). Adopted (owner):
  - branch card, sliding 72 h gap with a 7-day span cap;
  - card-vs-lead arm (replaces the LLM event line), flip-rate rule (< 3% drops the reverse pass);
  - veto recall loss, per-entity 15% cap, a $0 budget replay at $0.25/$0.50/$1.00, the burst-day slice.

  Deferred: the 65/35 two-bucket pool. The gates are unchanged (Wilson).
- [x] Guardrails spec (`adr_036_implementation_guardrails_fair_share_budget_branch_card_builder.md`) adopted with 5 changes (owner):
  - a round-based proposal frontier;
  - a PERSON/ORG gate set;
  - the mega-entity loophole measured, not fixed;
  - card facts matched by entity_id / number value / absolute date;
  - card-level branch vetoes.

  Telemetry counters added.
- [x] Owner: ADR-036 approved (accepted).
- [x] PM: research lane filed and released (`status: ready-for-dev`): OPS-57 #515, SYS-236 #516, SYS-237 #517, SYS-238 #518, SYS-239 #519, SYS-240 #520 (R0-R3, <= $1), SYS-241 #521 (R4-R5, <= $4).
- [ ] SDE: OPS-57 / SYS-236 / SYS-237 / SYS-239, then SYS-238, then SYS-240 and SYS-241. Offline lane; the 2026-11-23 SDE order stays first. The ready-for-qa limit (6) still applies.
- [ ] PM: file the build lane (7 drafts in `product-manager/entity-timeline.md`) after SYS-241 lands and SYS-133 #310 passes.

## 2026-11-24: PM interview, entity timeline (owner aligned)
- [x] PM: owner interviewed; goal is a "Linimasa" of key moments on /entitas (`.10x/decisions/product-manager/entity-timeline.md`). Sugiono probe: the archive really starts ~2026-09; no backfill in v1 (EXPERIMENTS.md 2026-11-24).
- [x] Research: `reports/Entity timeline event salience.md` (salience formula, four-signal clustering, gates with Wilson sample sizes, no Indonesian benchmark).
- [ ] CTO/architect: design the research experiment (syndication collapse, purity sweep on the top 20 entities, spliced-moment judge calibration). Offline, alongside the queue.
- [ ] PM: file the build ticket after SYS-133 #310 passes QA and the research meets the gates.

## 2026-11-23 (night): dev run + PM/CTO proposal (awaiting owner)
- [x] Dev: SYS-231 r2 (693d05d) and OPS-53 (3303a3d) ready-for-qa. SYS-135 --check built (19021fe): 10 of 50 lines exist. OPS-53 AC4 partial: rail agreement 0.522 on 23/50, Gemini free tier 20/day.
- [x] Owner: D2 decided (glm-5.3-flash, OPS-54 #512, released). CTO proposal for D1/D5/D3 in `.10x/decisions/cto/quality-judging.md`.
- [x] Owner: D1, D3, D5 approved as written (SYS-135 AC4 changed; OPS-55 #513 filed and released; SYS-225 prune pre-approved behind 6 gates), recorded in `.10x/decisions/product-manager/quality-judging.md` (SYS-135 N, Gemini paid tier, SYS-225 prune approval, rail research, OPS-54 kappa floor).
- [ ] Dev: resume `judge_panel.py --task rail --calibrate` after the 11-24 and 11-25 Gemini resets.

## 2026-11-23 (late): QA run + PM on the blockers (owner decided)
- [x] QA: SYS-229 #502 and SYS-230 #503 PASS (closed). SYS-227/228 HELD (AC4 1 of 3). SYS-133 BLOCKED by #510 (AC5 cold p95 1807.8 ms). SYS-231 BLOCKED by #511 (AC3 arcs off).
- [x] Owner: SYS-231 released for round 2 (#511, AC3 unchanged). SYS-133 #510 held until SYS-234 is handed off; AC5 stays cold.
- [ ] SDE order: OPS-53 #509, then SYS-231 round 2 (small; before SYS-135's `--check`), SYS-225 AC4, SYS-234 #507, then SYS-133 round 2 (#510), then SYS-135 AC4.
- [ ] QA: SYS-227/228 AC4 after the 11-23 and 11-24 21:00 runs.

## 2026-11-23 (evening): held tickets (QA + PM + CTO, owner decided)
- [x] SYS-226 #498 PASS, closed. SRC-47 #157 PASS, closed (AC3 -> replay, 575/575).
- [x] AC changes: SYS-225 AC4 judge every merge + per-merge undo; SYS-135 AC4 + name check. Both ready-for-dev.
- [ ] QA: SYS-227/228 AC4 after the 11-24 21:00 runs. Queue: 2.
- [ ] SDE: OPS-53 #509 -> SYS-225 (merge task, per-merge undo, --prune) -> SYS-234 #507; SYS-135 after SYS-229/230/231.

## 2026-11-23 (afternoon): no owner hand checks (CTO + PM, owner aligned)
- [x] QA run: all 6 HELD, 0 blockers (ledger commits 68a5f7f..2aa1010).
- [x] Owner: no hand checks; research before the build (ADR-035, `decisions/cto/quality-judging.md`). write-ticket rules 3 and 8.
- [x] OPS-53 #509 filed and released (judge panel). AC changes: SYS-135 AC4, SYS-225 AC4 (both back to ready-for-dev); SYS-226 AC3, SYS-228 AC5 decided.
- [ ] SDE order: OPS-53, then SYS-225's merge task + 300-merge run, then SYS-234 #507; SYS-135 `--check` after SYS-229/230/231.
- [ ] QA: SYS-226 (AC3 decided), SYS-227/228 AC4 runs 2-3 (11-23, 11-24 21:00), SRC-47 AC3 through 11-28 19:00.

## 2026-11-23: PM status check (entity pages)
- [x] Rail v2 held-out PASS 156/1,202 = 0.130 (9e7ee77). Owner re-label (3307d40) reverted at the owner's request (a34dabf); 0.130 stands.
- [x] SYS-225 merge batch 1 applied on production (261/274 groups); SYS-224 closed.
- [ ] QA queue at 6 (SYS-225/226/227/228, SYS-135, SRC-47): dev starts nothing new until QA reviews.
- [ ] SYS-228 AC4: run 1 of 3 (2026-11-22); runs 2-3 are the nightly builds after 11-23 and 11-24 extraction.
- [ ] Dev after QA: SYS-234 #507 (rail v2 build), then SYS-133 #310; SYS-229/230/231 (Terkait fixes) ready-for-dev; SYS-232/233/235 unreleased.
- [ ] Research next: SYS-226 tie-break (437 pairs parked after the 0.875 pilot), same process as the rail.

## 2026-11-21 (night): dev run + PM/QA decisions
- [x] Dev: SRC-65, SYS-135, SYS-224 handed off (ready-for-qa queue 5: #501, #312, #496, #157, #145).
- [x] Owner: SYS-224 resume now (done), SYS-135 label "Terkait (satu grup usaha):" (done).
- [ ] Owner: SYS-135 AC4 source. ~1 line per edition, so 50 lines need ~50 replayed days (est. $1.5-3); options: hybrid / full replay / wait for live.
- [ ] SDE next: SYS-225 (the queue reaches 6 with it).
## 2026-11-21 (evening): QA round + owner decisions
- [x] QA: SRC-64, OPS-52, SYS-222, SYS-223 PASS (closed). SRC-42 and SRC-47 HELD on run ACs. SRC-65 #501 filed.
- [x] Owner: SRC-47 AC3 time-boxed to the 11-28 19:00 run. SRC-65 released as P3 filler.
- [ ] QA: SRC-42 AC3 after tonight's SINDONEWS full_text; SRC-47 AC3 on any run through 11-28 that lists a soft-host URL.
- [ ] SDE: SYS-224 first; SRC-65 during the SYS-225 hand check.
## 2026-11-21 (late): entity pages -- owner aligned on C done properly
- [x] Owner aligned. Reviewer points accepted: batch 1 = top 500, registries/Wikidata before the LLM, rail bar pre-registered, tokoh terpegah separate.
- [x] Concentration measured: top 500 persons+orgs hold 0.328 of their mentions; hubs are 4 locations >= 5% of articles (EXPERIMENTS.md 2026-11-21).
- [x] PM plan revised and bars frozen (`decisions/product-manager/entity-pages.md`); CTO Wikidata and batch-size rows revised.
- [x] PM: filed SYS-224..228 (#496-#500) and rewrote SYS-133 #310 and SYS-135 #312. ADR-034 written. Closed 15 stopped entity-links tickets as not planned; tracker #315 rewritten.
- [ ] Owner: bring KSEI rows into SYS-222 #494's scope, since it blocks SYS-225.
- [ ] SDE: SYS-224 first.
## 2026-11-21 (night): entity pages after G2
- [x] PM + CTO: deep research done (`reports/Products built on news entities.md`); fragmentation measured (EXPERIMENTS.md 2026-11-21).
- [x] PM/CTO: phased plan written (decisions/product-manager/entity-pages.md, decisions/cto/entity-pages.md).
- [x] Owner aligned 2026-11-21 late (above).
## 2026-11-21 (evening): G2 hand check done -- FAIL
- [x] Owner: 150 verdicts + 50 recall filled. SDE: `score` -> overall 0.567, supplier_of 0.424, lender_to 0.500 (G2: FAIL); EXPERIMENTS entry 0b29b9d; posted on #300. Claude's second read: 142/150 agree (kappa 0.89).
- [x] CTO: stop at "clean knowledge base + Terkait"; no SYS-124 (`decisions/cto/entity-links.md`, 2026-11-21 evening). **Owner aligned.**
- [x] PM: decision noted (`decisions/product-manager/entity-links.md`, 2026-11-21 evening); G2 recorded on #315.
- [ ] Owner: close SYS-124 #301, SYS-127 #304, SYS-131 #308, SYS-129 #306 as not planned.
- [ ] QA: SYS-123 re-checks AC1, AC2 (changed) and AC4.
## 2026-11-21 (QA round + PM on the holds)
- [x] QA: SYS-122, SYS-210, SYS-211 PASS (closed). SRC-47, SYS-123, SYS-142 HELD (no round consumed).
- [x] Owner: SYS-123 pilot 2 approved (`run --per-group 80`, ~$0.13); owner fills all 150 verdicts personally.
- [x] SDE: run SYS-123 pilot 2 off-peak, then `sample --pilot reports/link_pilot_2.jsonl`.
- [x] Owner: fill the hand check (150 `verdict`, 50 `missed`); then `score`, EXPERIMENTS entry. G2 on #315 still open.
- [ ] QA: SYS-142 AC4 after the 07:00 crawl finishes; SRC-47 AC3 on the first run that lists a soft-host URL.
## 2026-11-21 (later): PM, which tickets to release
- [x] QA 11-21: SYS-213/216/217/219/220/221 closed; the ready-for-qa queue is empty.
- [x] PM: SYS-208 re-measured at $0 (2 of 3 on-topic, so AC2 holds without code); SYS-210/211 found superseded by SYS-151. Comments ask QA to close all three.
- [x] Owner released the P3 lane: SRC-64 #492 (new, split from SRC-47), SRC-47 #157 (OKEZONE only), SRC-42 #145, SYS-142 #324, all rewritten in bounded form (`decisions/product-manager/backlog-priorities-2026-11-21.md`).
- [x] ~~QA: close SYS-208, SYS-210, SYS-211~~ QA reviewed: none closes. 2 of 4 clause probes fail and the SYS-208 class reproduces (BI-rate question); PM withdrew (`decisions/qa/close-recommendations-2026-11-21.md`).
- [x] Owner approved the AC changes (2026-11-21): SYS-211 (retry names the sentence), SYS-210 (skip pinned + named log reason), SYS-208 (AC2 on the BI question, df=0 nonsense string). SYS-210/211 released; SYS-208 open, unreleased.
- [ ] Dev order: SYS-122, SYS-210, SYS-211, SRC-64, SRC-47, SRC-42, SYS-142, then SYS-123.
- [ ] Owner: SRC-56 TEMPO (retire or wait); close SYS-129 #306.

## 2026-11-21: PM, after the production loads
- [x] Dev: SYS-216, SYS-217, SYS-219 on production (backup, company + alias load, sector load, KSEI re-ingest); live ACs met.
- [x] SYS-213 B1 clears with no code change; handed back to QA (owner). G1 report: statistic 0.979, p 0.9927, FAIL.
- [ ] QA: SYS-216, SYS-217, SYS-219, SYS-213 (round 2, B1 #489 only).
- [x] Owner: SYS-220 #490 released as ready-for-dev (option A). Sector freshness parked until G1.
- [x] Owner: G1 decided on #315: FAIL; group_divergence dropped; continue to the M2 pilot (G2) only.
- [x] PM: SYS-221 #491 (A2), SYS-122 #299, SYS-123 #300 rewritten in bounded form.
- [x] Owner released SYS-221, SYS-122, SYS-123 (2026-11-21).
- [x] Dev: SYS-221 built, ready-for-qa (b9b99b5); applied to production 2026-11-21 (owner-approved, backup first), AC3 met.
- [ ] Dev: SYS-122, then SYS-123: paused, the QA queue is at 6 (SYS-213, 216, 217, 219, 220, 221).
- [ ] Owner: close SYS-129 #306 as not planned.
- [ ] Dev: SYS-220.

## 2026-11-20: PM, next dev release
- [x] QA 11-20: SYS-118/119/121/212/215 closed; SYS-213 qa-failed on AC3 (#489, sectors empty).
- [x] Owner released SYS-216 #485, SYS-217 #486, SYS-219 #488 as `status: ready-for-dev` (`decisions/product-manager/backlog-priorities-2026-11-20.md`).
- [ ] Dev: SYS-216, SYS-217, SYS-219 in that order. One prod re-ingest for SYS-217/219 AC3; SYS-216 AC4 load. Backup + owner approval.
- [ ] QA: SYS-213 round 2 (B1 #489 only) after all three are on production; then owner G1 call.

## 2026-11-19: PM, next dev release
- [x] Owner released 4 tickets as `status: ready-for-dev`: SYS-215 #484, SYS-118 #295, SYS-212 #478, SYS-213 #479 (`decisions/product-manager/backlog-priorities-2026-11-19.md`).
- [ ] Dev: SYS-121 (needs the KSEI file), then SYS-215, SYS-118, SYS-212, SYS-213. Stop at the 6 ready-for-qa cap.
- [ ] Owner: the KSEI > 1% holder file (G1's critical path); approvals for the SYS-215 / SYS-118 production writes.
- [ ] PM/QA: re-measure SYS-208 before releasing or closing it.
- [x] Owner: KSEI file supplied (`data/ksei/`, as_of 2026-10-30); monthly Telegram reminder registered (7th, 09:00).
- [x] Owner: group rule = >= 20% OR controller/affiliate flag, custodians excluded; SYS-121 AC5 and SYS-212 AC5 added (`decisions/product-manager/entity-links.md`).

## 2026-11-18 (night): CTO, held items
- [x] Owner: non-IDX tickers are cleared (SYS-215 #484), not merged. `decisions/cto/entity-links.md`.
- [ ] Owner: approve the SRC-63 NULL write (fresh backup first); confirm SYS-120 AC4 on #297; springboard#45 (SYS-120 AC3).
- [ ] QA: SYS-119 AC4 query 2 after the 21:00 run; query 1 after SYS-215 is applied.

## 2026-11-16: entity-links review and plan (SYS-113 #290)
- [x] Review against today's store: `.10x/reviews/2026-11-16-entity-links-review.md`; probes in EXPERIMENTS.md 2026-11-16.
- [x] ADR-009 written (Proposed). Decisions: cto, product-manager, architect, staff-engineer, engineering-manager, senior-engineer `entity-links.md`. PRD section 3 updated.
- [x] Owner answered D1-D8 (2026-11-16): yes to D2-D8, no to D1 (the link job keeps the wide queue, ~$66 + ~$18/mo). ADR-009 Accepted; spec revised.
- [x] Tracker #315 rewritten; M1 tickets in bounded form: SYS-114..121 edited, SYS-212 #478 (groups) and SYS-213 #479 (backtest, G1) filed. M2-M4 tickets are rewritten when their milestone starts.
- [ ] Owner: SYS-120 access + six facts.
- [ ] Dev: SYS-114 #291 first; docs uncommitted.

## 2026-11-15: SYS-152 owner decision
- [x] Owner confirmed AC1 (OMC refused) and AC4 (90% retired, rate reported). Recorded in newsletter-story-arcs.md; commented on #342.
- [ ] QA: close #342 on that reading.

## 2026-11-15: PM backlog prioritisation
- [x] Priorities in decisions/product-manager/backlog-priorities-2026-11-15.md.
- [ ] Owner: #342 AC4 reading. [ ] Dev: SYS-204, SYS-205, SYS-207, re-verify SYS-112.

# Project Status

## 2026-11-18: CTO, order to G1
- [x] Owner: SYS-120 released (`status: ready-for-dev`); SYS-118 held until SYS-117's production merge (commented on #295). Dev order: SRC-63, SYS-209, SYS-117, SYS-119, SYS-120, SYS-121. `decisions/cto/entity-links.md`.
- [ ] Owner: the KSEI file (SYS-121) and the IHSG backfill (springboard#45). These, not code, set G1's date.

## 2026-11-18: PM, SYS-120 price facts
- [x] Owner pointed at `Stock Signal 2.0`, which is a parquet lake, not a DB. Six facts posted on #297. Spec, architect and PM entity-links files updated; EXPERIMENTS.md 2026-11-18.
- [x] Owner: IHSG gaps (10 sessions) are fixed in the lake (springboard#45, widened). SYS-120 keeps AC1 and gets AC5 (fail on a gap). AC3 now checks the lake is unchanged, in place of a refused write.
- [ ] Owner/Springboard: backfill IHSG (springboard#45). SYS-120 AC3 and the SYS-213 backtest wait on it.
- [ ] PM/owner: release SYS-120 to dev (its unit ACs are not blocked). Recommendation: SYS-213 AC3 adds a survivorship caveat.

## 2026-11-17 (evening): PM, next dev work
- [x] Dev queue empty. Owner released 6 tickets as `status: ready-for-dev`: SRC-63 #480, SYS-209 #474, SYS-117 #294, SYS-118 #295, SYS-119 #296, SYS-121 #298 (`decisions/product-manager/backlog-priorities-2026-11-17.md`).
- [ ] Dev: run the orchestrator. Order: the two P2 bugs, then M1 oldest first.
- [ ] QA: SYS-211 #477, check it and close it as superseded by SYS-151's changed AC2.
- [ ] Owner: SYS-120 price-DB access and six facts (blocks SYS-213); the KSEI file for SYS-121.

## 2026-11-17 (later): PM, SYS-151 AC4 decision after QA round 3
- [x] QA r3: SYS-114/115/116 passed and closed; SYS-151 NEEDS-DECISION (B2 #483, AC4).
- [x] Owner: AC4 changed to "no harm": fallbacks 8 = 8, 0 unattributed facts (hand-check), repetition measured live. newsletter-story-arcs.md.
- [ ] QA: hand-check the 12 memory arcs; on 0 unattributed, close #483 and #341.
- [ ] Owner: `NEWSLETTER_ARCS=1` once #341 closes; QA's 2-week watch reports misses and the repetition share.

## 2026-11-17: PM, SYS-151 AC1 decision
- [x] Dev step 1 (free): `terkait_ids` overlap is the wrong same-story signal (0/3 Gibran days). Whole cluster: 19/32 top stories linked, 0 clearly wrong.
- [x] Owner: AC1 -> `cluster_ids`; AC4 unchanged until the replay (report refusals and fallbacks). `.10x/decisions/product-manager/newsletter-story-arcs.md`.
- [ ] Dev: SYS-151: new AC1 + per-sentence AC2 guard, then the Gibran replay (~$0.75). QA round 3/3 after.
- [x] SYS-114 B1 #481 fixed (f97078a), ready-for-qa; AC4 waits on the next crawl.

## 2026-11-16: CTO, SYS-151 story memory (owner decisions)
- [x] Found the 11-09..13 Gibran replay (EXPERIMENTS.md 2026-11-16) that QA missed: repetition 0.333 with and without memory, refusals 29 vs 26.
- [x] Owner: memory stays the go-live gate; AC4 read FAIL; AC2 changed to per-sentence. `.10x/decisions/cto/newsletter-story-arcs.md`.
- [ ] Dev: SYS-151 last round (diagnose the 11-10..12 non-match for free, per-sentence guard, Gibran replay ~$0.75).
- [ ] QA: SYS-151 round 3 of 3 on the new replay. SYS-114 is blocked on #481 (ANTARANEWS published_at).

## 2026-11-15: SDE of QA's 11-11 qa-defects
- [x] #458 (major), #459, #460, #461 fixed; REPAIRABLE gate test added. Red 1c8c234, fix commit after it. Unit 4,416 / 5 skipped; 23/23 mutants killed; tests/qa 55 -> 32 failing, 0 new.
- [x] Parents #387 #392 #390 #457 moved to `status: ready-for-qa`. Pushed `dev`; dev -> main PR opened (#335 was merged).
- [ ] QA: the four parents (`.10x/decisions/sde/qa-1111-defects.md`).
- [ ] Dev next: SYS-204 (#462), SYS-205 (#463), SYS-206 (#464) + SYS-201 (#455).

## 2026-11-14: PM, owner decisions on QA 2026-11-11's open questions
- [x] Contrast words protected from the repair: SYS-204 (#462) filed.
- [x] Colloquial follow-up openers keep the thread: SYS-205 (#463) filed.
- [x] A hedged source completion must not back a stated end: SYS-206 (#464, P2) filed; fix it alongside SYS-201 (#455).
- [x] Owner reads on #126 / #239 / #240 / #242 delegated to QA (commented on each). QA closes them on a current edition (2026-11-13 or later).
- [ ] Dev: #458 (major) first, then #459, #460, #461, the REPAIRABLE gate test, then SYS-204, SYS-205, SYS-206 + SYS-201.
- [ ] QA: the four delegated tickets; SYS-202's scheduled extraction (not checked live yet).

## 2026-11-11: QA of the ready-for-qa queue (fde6580, SYS-202, SYS-203)
- [x] QA audited 8 parents at 5e1ea30. Closed #450 #451 #452 #453 #454 #425. Filed #458 (major), #459, #460, #461 (minor); 3 are regressions from the fixes. Report: `.10x/reviews/2026-11-11-qa-report.md`.
- [x] qa-passed: #327, #328, #338, #456. qa-failed: #387 (#458), #390 (#460), #392 (#459), #457 (#461). Unit 4,355 / 5 skipped; integration 229 / 1 skipped.
- [ ] Dev: #458 first (fail-open on the live MSCI gate), then #459, #460, #461; add a `REPAIRABLE` gate test (mutant survives).
- [ ] QA: check tonight's 21:00 extraction for SYS-202 (not in its Done-when; UNVERIFIED).
- [ ] Owner: colloquial openers (Udah/Bener/Serius) and unlisted contrast words (Kendati/Sebaliknya/Hanya saja) -- in or accepted cost? #126/#239/#240/#242 still wait on owner reads.

## 2026-11-11: NLI natural set pilot (SYS-200 #430)
- [x] Owner chose to pilot on the 69 stored `nli_shadow` rows now, instead of waiting for about 200 (PM nli-faithfulness).
- [x] SDE: pilot done (6b79540). Agreement 63/69; 5/63 unsupported, all residual; v2 catches 2/5 with 2% false flags, arm A 1/5 with 7%.
- [x] Owner ruled on the 6 disagreements; natural.jsonl written (69 rows, 5 unfaithful). v2: 3/5 at 3% false flags (tau 0.6).
- [ ] Top up to ~200 rows around 11-17, with item dates in the labelling prompt.

## 2026-11-10 (after the owner's SumoPod top-up)
- [x] SYS-202 (#456, P0) found and fixed in 334ecdc. deepseek-v4-flash ignores `thinking: disabled` and answers empty; both call sites now send `reasoning_effort="none"`. Status: ready-for-qa; QA checks the 11-10 12:00 newsletter and the 21:00 extraction.
- [x] #425 replay measured on 334ecdc: 13/20 = 65% after the retry ($0.61). Final refusals: style 2, date 2, sebab 1, length 1, json 1.
- [x] Per the owner's rule (< 90%), filed SYS-203 (#457): live acceptance, deterministic length trim first. #338 stays qa-failed.
- [x] Owner decision (PM): the aim is no false fact. Fact checks are never loosened, and the 90% target is replaced. SYS-203 is rescoped to repairing length / style / structural-json refusals (ADR-033).
- [x] SDE: SYS-203 built (983702d; unit 4,355, integration 229, 12/12 mutants killed).
- [x] Replay arcs-v8-203, re-run 2026-11-11 after the 11-10 run was stopped by low memory: 13/20 built (2 repaired), 7 fallbacks, 6 of them fact refusals and 1 blocked by the negation safeguard. Posted on #457 and #425; #457 and #338 are ready-for-qa.
- [x] Owner (2026-11-11): the 2 repaired arcs are accepted, and the negation block stays (#457). No code change.
- [ ] 11-10 19:00 crawl and 21:00 extraction did not run: the host slept from ~19:00 to 04:20, and the extraction fired at 04:21 while Postgres was restarting. The next scheduled runs should be normal.

## 2026-11-10: SDE of QA's 11-08 qa-defects
- [x] Fixed #450/#451 (closed opener class), #452 (movement builder admission; class rebuilt), #453 (place before a month), #454 (restated completions). ADR-032 amended. Not pushed.
- [x] Parents #327 #328 #390 #387 #392 moved to `status: ready-for-qa`. Unit 4,331 / 5 skipped; integration 229 / 1 skipped; 26/26 mutants killed.
- [ ] #425: replay still BLOCKED by the SumoPod key budget (re-tried 2026-11-10 04:43). #338 stays qa-failed. The cap also stopped the 11-07..11-09 editions and the 11-09 extraction.
- [ ] SYS-201 (#455, P3): a negated stated end backs a prose end. Filed, not fixed.

## 2026-11-08: QA of the ADR-032 fixes (4175812)
- [x] QA audited 6 parents at 02cad04 (baseline 84c3567). 8 defects closed (#448 #449 #440 #446 #445 #421 #422 #423); #450-#454 filed (4 regressions). Report: `.10x/reviews/2026-11-08-qa-report.md`.
- [x] #331 qa-passed; #327 #328 #390 #387 #392 qa-failed. Unit 4,274 / 5 skipped; integration 229 / 1 skipped; 4/4 QA mutants killed.
- [ ] Owner: rule on ADR-032's trade-off (#450: common nouns and lower-case company names as subjects).
- [ ] Dev: #450/#451 (major; the fallback is live while the SumoPod key is capped), then #452, #453, #454.
- [ ] Still blocked: #425 replay (SumoPod key budget). Still held on owner reads: #126, #239, #240, #242.

## 2026-11-08: SDE of QA's 11-06 qa-defects
- [x] Fixed #448/#449 (opening common word), #440 (movement words), #446 (named time vs place), #445 (diselesaikan pada), and the held-out #421/#422/#423 shape. ADR-032: two word classes built from the archive (`scripts/build_word_classes.py`). Commit 4175812, not pushed.
- [x] Parents #327 #328 #331 #390 #387 #392 moved to `status: ready-for-qa`. Unit 4,271 / 5 skipped; integration 229 / 1 skipped; 32/32 mutants killed.
- [ ] #425: the replay was BLOCKED by the SumoPod key budget (Spend 61.50 = Budget 61.5). Owner: raise the cap; then re-run `replay_story_arcs.py --out-dir digests/preview/arcs-v7-425 --seed 425`. #338 stays qa-failed.
- [ ] Owner: the same cap will stop the 12:00 edition, the 21:00 extraction and Tanya Berita answers.

## 2026-11-06: QA of the 11-05/06 defect fixes + owner decisions (ADR-031)
- [x] QA audited 14 parents at 9d9ad16. 18 defects closed; #440-#449 filed (4 regressions: #440, #446, #448, #449). Report: `.10x/reviews/2026-11-06-qa-report.md`.
- [x] Owner: arc gate word lists frozen (ADR-031). #441, #442, #443, #444 and #447 were closed as accepted gaps, and #445 was narrowed to "diselesaikan pada" (seen in arc output). #393, #381 and #376 are now qa-passed.
- [x] Owner: #425 closes on a re-run of SYS-150's replay after #440 is fixed (about $0.5-0.8).
- [ ] Dev: #440 (cause-follows reads adverbs), #446 (dari-place), #448/#449 (opening word is no subject), #445 narrowed, #421/#422/#423.
- [ ] Dev/QA: after #440, run `replay_story_arcs.py` on 10-08..10-12; >= 90% closes #425, else file live acceptance (length trim first).
- [ ] Still held on owner reads: SYS-40 (#126), SYS-82 (#239), SYS-83 (#240), OPS-42 (#242).

## 2026-11-05: QA of SYS-197/198 + owner decisions (ADR-030)
- [x] QA: SYS-197 (#427) and SYS-198 (#428) qa-failed. Filed #431-#439 (qa-defect).
- [x] Owner decisions (ADR-030): (1) the whole sentence is the hypothesis, #435 closed not-a-defect; (2) the natural set lives in SYS-200, no export before #436/#437; (3) families kept, leak gated by wrong-premise AUC <= 0.65 (measured: A 0.52-0.59, B v2 0.51-0.62, holds).
- [ ] Dev: SYS-197 open defects #431 (narrowed: grouped folds + restated numbers + AUC mark in compare), #432, #433, #434.
- [ ] Dev: SYS-198 open defects #436, #437 (both block SYS-200), #438, #439.
- [ ] Still held on owner reads: SYS-40 (#126), SYS-82 (#239), SYS-83 (#240), OPS-42 (#242).

## 2026-11-04: SYS-197 validity settled (ADR-026/027)
- [x] The owner could not judge the ADR-025 y/n. Switched the blind labeller to Gemini (ADR-026): one y/n agreement 33/40 failed, but 4 of the 7 were rubric-definition disputes.
- [x] Split validity into label_ok (gated: 37/40 holds; the owner ruled the 3 meaning disagreements: 1 Gemini, 2 Claude) and type_ok (Claude; a misfit goes to the `other` bucket). ADR-027.
- [x] All 5 families keep on label_ok. `tests/fixtures/nli_eval/handcheck_final.csv` written for SYS-199. Scorer 14 + labeller 7 tests; 5/5 scorer mutants killed.
- [x] SYS-197 filter: `filter_nli_pairs.py` moves 142 type misfits to `other` (denial 92, cause 50); hand check 8/9 caught, 0 false; generator seed rule fixed; `pairs.jsonl` written. SYS-197 ready-for-qa.
- [x] SYS-198: 12:00 edition wrote 20 rows (20/20 scored), +124.5 s; ready-for-qa.
- [x] Filed SYS-200 #430: natural set from live `nli_shadow` rows (needs about 10 editions).
- [x] SYS-199 arm A: held-out recall 0.9 at <= 3% false flags on cause/denial/end/schedule; hedge needs tau 0.95 (36% false flags on restatements). EXPERIMENTS.md + #429 comment.
- [x] Owner chose arm B (cost-efficient, can become the production check), in a separate `venv-train/`, ~$0.75 spend (cap $2). ADR-028. Arm C not run.
- [x] SYS-199 arm B: B1-B7 done ($0.72). Perfect on targeted pairs but flags 96-100% of exact copies (identity control); hedge gain not real. Not usable as trained. EXPERIMENTS.md 2026-11-04 arm B.
- [x] Owner: retry arm B once (2026-11-05). ADR-029: near-copies in training + separate exam file; pass criteria fixed in advance; cap $1.
- [x] Arm B retry R1-R7: v2 passes ADR-029 on all five types (hedge ff restated 0.04, identity 0.00, near-copy 0.04). Total arm B spend $1.13.
- [ ] SYS-200: score arm A and arm B v2 offline on the natural set; owner sign-off per type; owner decides whether the shadow switches to v2.
- [ ] SYS-199: natural set SYS-200, owner sign-off per type.

## 2026-11-03: finish the NLI track + close the qa-passed set (owner: "finish as suggested")
- [x] Machine was off 2026-10-26 evening -> 2026-11-03 22:18: no crawl, extraction or edition 10-27..11-02. The catch-up newsletter wrote an EMPTY 11-02 digest (correct). Not a defect.
- [x] QA: 9 qa-passed tickets closed with the 10-20 evidence (SYS-79, SRC-59, SYS-139, SYS-147, SYS-149, SYS-193, DBT-72, DBT-73, DBT-75).
- [x] SYS-197: owner chose ADR-025 (Claude pre-labels, owner blind 40). Claude's labels: end 40/40, schedule 39/40, hedge/cause/denial 34/40 (borderline). Scorer `score_nli_handcheck.py` + 6 tests, 3/3 mutants killed.
- [ ] Owner: fill `tests/fixtures/nli_eval/handcheck_owner_blind.csv` (40 rows, valid y/n), then `score`.
- [ ] SYS-198: prod migration applied 10-25, NLI_SHADOW=1 set, 0 rows so far (the 10-26 edition built 0 arcs: SumoPod connection errors). Check `nli_shadow` after the 2026-11-04 12:00 edition, then post evidence + ready-for-qa.
- [ ] Generator filters (denial seeds without a denial verb; cause edits after 'sehingga') before SYS-199.
- Fixed in passing: tests/fixtures/nli_eval/*.jsonl were CRLF on disk (index LF), re-checked out; unit 3,999 / 5 skipped.

## NLI faithfulness (2026-10-25): design approved, planning next
- [x] Brainstorm, spec `.10x/specs/2026-10-25-nli-faithfulness-design.md`, ADR-024, tickets SYS-197 #427 / SYS-198 #428 / SYS-199 #429.
- [x] Planning complete (EM + senior-engineer files). Implementation started: SYS-198 T1-T5 and SYS-197 E1-E3 (no spend). E4 pair generation + E5 hand check wait on the owner.
- [x] Implemented: SYS-198 code + tests + mutants; SYS-197 harness + golden fixture. Waiting on owner: prod migration, NLI_SHADOW=1 + NLI_MODEL on the 12:00 job, pair-generation spend, hand-check time, torch CUDA build question.
- [ ] (old line) SYS-197 (eval set) and SYS-198 (shadow) in parallel; SYS-199 after both.
- Owner decision: NLI regardless of Indonesian accuracy; shadow first; supersedes gate-lexicon decision 7.

## Project: NewsAggregator
**Current Phase:** QA 2026-10-20: whole queue audited (26). 9 qa-passed, 13 qa-failed, 4 held (owner reads). New qa-defects #413-#425. Next: brainstorm a general design for the lexical gates (owner agrees the list fixes do not close the class).
**Last Updated:** 2026-10-20 by QA
**Health:** At Risk (SYS-181 P1 class still prints a swapped-subject cause in the gate; arcs=1 live; the 10-19 edition had no false fact)

## Progress

### QA 2026-10-20: the whole ready-for-qa queue
- [x] 26 tickets: qa-passed #234 #260 #320 #337 #339 #344 #345 #347 #394; qa-failed #327 #328 #331 #338 #342 #343 #376 #381 #385 #387 #390 #392 #393; held #126 #239 #240 #242.
- [x] 13 qa-defects closed as verified, #405 not-a-defect, #401 open (owner: option a). New #413-#425.
- [ ] Brainstorm: a design for the closed word lists (causal/hedge/denial/end/plan/-nya) before more send-back fixes.
- Report: `.10x/reviews/2026-10-20-qa-report.md`.


### SDE 2026-10-20: QA's 2026-10-19 qa-defects (#398-#412) -- 13 FIXED, 2 DISPUTED; 11 parents back to ready-for-qa
- [x] #398 #399 #400 #402 #403 #404 #406 #407 #408 #409 #410 #411 #412 FIXED; #401 FIXED except "terimbas" (DISPUTED, conflicts with SYS-184's test); #405 DISPUTED (refuses the live MSCI true end).
- ADR-022 (follow-up: -nya word after "yang" is no reference; object phrase to clause end), ADR-023 (arc guards). Measured live: risk/object/held-out sets equal, QA's switches 6/20 -> 17/19.
- Feature file: `.10x/decisions/sde/qa-1019-sendbacks.md`. Committed on `dev`, NOT pushed (dev is 300+ commits ahead of origin; owner's call).

### QA 2026-10-19: audit of the 10-18 arc queue + 10-19 web queue
- [x] 10 closed with evidence comments.
- [x] 15 qa-defects filed (#398-#412); 11 parents `status: qa-failed`, 10 closed parents `status: qa-passed`.
- [ ] Dev: fix #398-#412; QA re-runs `scripts/experiments/qa_2026_10_19/defects/` and closes each qa-defect.
- Report: `.10x/reviews/2026-10-19-qa-report.md`.


### SDE 2026-10-19: QA's 2026-10-13 queue -- done, 8 ready-for-qa (e6637a9, 6c934c0)
- [x] SYS-194 [x] SYS-144+145 [x] SYS-146 [x] DBT-60 [x] DBT-70 [x] DBT-71 [x] SRC-62
- Unit 3,879 / 5 skipped; integration 225 / 1 skipped; QA file 10-13: all SYS-144/145, DBT-60, DBT-67/70 reds green (SYS-143's 5 noted-not-filed stay red, as at HEAD).
- Mutants (copy): 22 follow-up/keyword + 9 DBT-60 + 2 DBT-70 + 3 SRC-62 + QA's 4 DBT-71/68: all KILLED; qa1013_dbt60_no_strip retired (equivalent).
- Production (read-only): QA held-out B 22 -> 30/35, held-out sets 28 -> 33/40 and 12 -> 15/30, other sets equal; 1 pair worse = ADR-021's accepted cost. SYS-146 29 -> 36; "Siapa pemimpinnya Danantara?" 2/5 (SYS-195). Replay identical.

### SDE 2026-10-19: QA's 2026-10-13 queue -- design + plan
- Owner (2026-10-19): ADR-021 "Anaphor gate + list" for SYS-144/145; SYS-146's off-subject ranking is a separate ticket (SYS-195 #397).
- Measured before deciding (production, read-only, no model call): `scripts/experiments/sys144/measure_name_gate.py` -- HEAD vs list vs name gates on 9 pair sets, two held-out sets written before their runs; `sys144/mine_nya_adverbs.py` (20k articles); `sys146/measure_nya_terms.py` (29 -> 35 on-topic).
- Filed: SYS-194 #396 (FTS ORDER BY has no unique last key: same question, different cards), SYS-195 #397.
- Plan: engineering-manager/qa-1013-queue.md.

### SDE 2026-10-18: QA's 10-18 queue -- done, 13 ready-for-qa
- **Owner decision 2026-10-18 (evening): keep `NEWSLETTER_ARCS=1`** for the 10-19 12:00 edition on the new gate code. Grounds: the new code is strictly stricter than what ran live 10-17/10-18 and fails closed to the plain story; the guards raised 0 exceptions on 6,231 real articles (EXPERIMENTS.md, fuzz_gate_on_corpus.py); SYS-152's measurement needs live sebab logs. QA keeps its sentence-by-sentence check; on the first false fact, set 0.
- Owner: SYS-188 every word of a half covered; SYS-189 gate with a purpose exemption (membuat/mendorong/menekan); SYS-192 any hedge word.
- ADR-020 (causal) + architect "2026-10-18 (dev)" (time checks: SYS-186/191/193, SYS-177, SYS-190).
- [x] SYS-188+181  [x] SYS-189  [x] SYS-185+192  [x] SYS-183+187  [x] SYS-186+191+193  [x] SYS-177  [x] SYS-190  [x] DBT-83 (ac5566a..e3ab148)
- Unit 3,804; QA files 10-14..10-18 724/724 (10-18 104/104); arc registry 339: 339/339 KILLED.
- Replays: causes 12/18 -> 9/26 backed (6 lost = owner's every-word rule; 8 new SYS-189 spans, 3 backed); end points 12/0 refused; running spans 6/0; periods 22/0.

### QA audit 2026-10-18: the SYS-152 send-back queue (ADR-019, SYS-186, SYS-174/177/178/179)
- Closed: SYS-182, SYS-184, DBT-82, SYS-174, SYS-178, SYS-179. Sent back: SYS-181 (name room; anaphor with own subject), SYS-183 (fronted list), SYS-185 (batal/membantah/tidak benar), SYS-186 (MSCI rephrased), SYS-177 (cue list/window). Held: SYS-152 (>= 90% unmeasured).
- Filed: SYS-188 #389 P1 (swapped subject), SYS-189 #390 P1 (didorong/dipengaruhi/seiring unchecked), SYS-190 #391, SYS-191 #392, SYS-192 #393, SYS-193 #394, DBT-83 #395.
- Unit 3,674; registry 87/87 KILLED; QA mutants 8/16 (4 real -> DBT-83); QA file `scripts/experiments/qa_2026_10_18/test_qa_1018.py` 41 green / 63 red; recheck_causes 12/18 reproduced. Report: reviews/2026-10-18-qa-report.md

### SDE 2026-10-17 (afternoon): QA's SYS-152 send-back queue -- done, 11 ready-for-qa; SYS-187 #388 filed
- Design: ADR-019 (owner: strict per half; OMC becomes an accepted false refusal) + architect/newsletter-story-arcs.md "2026-10-17 (dev)".
- [x] SYS-152 direction + SYS-181  [x] SYS-186  [x] SYS-182  [x] SYS-184  [x] SYS-183  [x] SYS-185  [x] DBT-82 (4018876 + SYS-186 commit)
- Causal recheck after: 12/18 backed (lost OMC = owner, Dadang = accepted, Padang 'belum surut' = true catch); 59+6 mutants KILLED. SYS-186 replays: 12 end points, 0 refused; live MSCI refused on its real source.
- [x] SYS-174 rework  [x] SYS-177  [x] SYS-178  [x] SYS-179 -- QA's 10-14..10-17 arc files all green (the 27 reds fixed); 66 related mutants KILLED; replays 6 running spans (all latar) 0 refused, no new future time
- Replay recheck before: 18 causal words in v4/v5/v6, 15 backed, 3 refused (MK, Ojol v5, karhutla v4).

### QA audit 2026-10-17: SYS-152 sent back, DBT-81 closed; SYS-181..185 + DBT-82 filed
- First live arc edition: 1 false fact (MSCI freeze 'hingga November 2026', source H2-2027), filed as SYS-186 #387 P1; QA recommends NEWSLETTER_ARCS=0 (#340).
- Unit 3,537; dev mutants 20/20 KILLED; QA mutants 9/17 (DBT-82); QA file `scripts/experiments/qa_2026_10_17/test_qa_sys152.py` 9/34 green (25 red = SYS-152 direction + SYS-181..185, all `kept` through parse). Report: reviews/2026-10-17-qa-report.md

### SDE 2026-10-17: SYS-152 built (ADR-018), ready-for-qa; DBT-81 fixed
- causal_check.py + story_arc `sebab` gate; 43 tests, 20/20 mutants, unit 3,537; offline replay 15/18 backed, MK refused. Details: decisions/sde/newsletter-story-arcs.md.

### 2026-10-17: SYS-152 design = ADR-018 (owner accepted); SYS-180 #379 shadow judge filed
- Prompt asks for a quote, code decides on both halves of the sentence, the judge only logs. Dev builds SYS-152 first.

### Owner 2026-10-17: NEWSLETTER_ARCS=1, SumoPod $6.35, extraction cap kept at $1.50

### QA 2026-10-17: SYS-150 ship gate
- Owner's blind A/B on arcs-v5: arcs won 5/5. QA hand-check first pass: same_thread 40/43 (93%); attributed 5/6. The MK arc invents a causal link, so SYS-152 goes to P0, with a design note: rule (b) on the cause clause alone passes it. Evidence on #340 and #342.

### QA audit 2026-10-16 late (eeb205c, HEAD 5445c2e)
- Unit 3,493. QA file `scripts/experiments/qa_2026_10_16_late/test_qa_1016_late.py`: 152/179 (27 red = the SYS-174 send-back + SYS-177/178/179, every one `kept`). Registry 25/25, QA night 18/18, QA late 11/11 KILLED. Replays reproduce (6 running spans, 0 refused). Report: reviews/2026-10-16-qa-report-late.md


### SDE 2026-10-16 (late night): QA's night queue -- done, ready-for-qa
- Design: architect/newsletter-story-arcs.md "2026-10-16 (dev, late night)". SYS-174 is judged by field: today never backs a running span; in the agenda only a day ahead does. The stricter all-field rule refused 6/39 true replay arcs.
- [x] SYS-171 rework  [x] SYS-174  [x] SYS-175  [x] SYS-176
- QA files 407/407 (night 140/140); 25 new or retargeted registry mutants + QA's 18 KILLED; replays HEAD vs tree identical. Details: decisions/sde/newsletter-story-arcs.md "2026-10-16 (late night)".

### QA audit 2026-10-16 night (1eff4b1, HEAD 98bb7c0)
- Unit 3,453. QA file `scripts/experiments/qa_2026_10_16_night/test_qa_1016_night.py`: 123/140 (17 red = the SYS-171 send-back + SYS-174/175/176). Registry 29/29 KILLED; QA mutants 17/18 by the dev suites (the 1 left -> the SYS-171 send-back). Replays and metrics reproduce. Report: reviews/2026-10-16-qa-report-night.md

### SDE 2026-10-16 (night): QA's evening queue -- done, ready-for-qa
- Design: architect/newsletter-story-arcs.md "2026-10-16 (dev, night)"; owner: "ke depan" windows count (SYS-171).
- [x] SYS-169 rework  [x] SYS-171  [x] SYS-172  [x] SYS-173
- QA files 267/267 (evening 68/68); unit 3,453 passed; 51/51 arc registry mutants KILLED in a copy; replays: no arc newly refused, metrics identical. Details: decisions/sde/newsletter-story-arcs.md "2026-10-16 (night)".

### QA audit 2026-10-16 evening (ee1b6cd + 7712d4f)
- Unit 3,421; QA file `scripts/experiments/qa_2026_10_16_eve/test_qa_1016_eve.py` 54/68 (14 red = SYS-169 send-back + SYS-171/172/173); dev arc mutants 26/26, DBT-80 retargets 25/25, QA mutants 14/16 by dev suites (2 -> SYS-169, SYS-172). Report: reviews/2026-10-16-qa-report-evening.md

### SDE 2026-10-16 (evening): QA's 10-16 queue -- done, ready-for-qa
- Design: architect/newsletter-story-arcs.md "2026-10-16 (dev)"; owner chose SYS-169 = refuse as `date`, SYS-168 = no bare "bulan/tahun ini".
- [x] SYS-169+168  [x] SYS-170  [x] SYS-167  [x] DBT-79  [x] DBT-80
- QA files 10-14/15/16 all pass; 28 arc mutants + 25 DBT-80 retargets KILLED; registry 0 stale, hygiene test guards it. Offline: v4 Padang "pekan ini" now refused (true catch). Details: decisions/sde/newsletter-story-arcs.md.

### QA audit 2026-10-16 (7e5a21a + SYS-161 fcda81c)
- Unit 3,344; QA file `scripts/experiments/qa_2026_10_16/test_qa_1016.py` 35/55 (20 red = the 4 new SYS tickets); dev mutants 12/12 + sys161 6/6 KILLED, QA's qa16 5/9 by dev suites (4 -> DBT-79); v4/v5/v6 metrics reproduce. Report: reviews/2026-10-16-qa-report.md

### SDE 2026-10-16: QA's 10-15 queue
- SYS-164 #359 (rework): "sejak <bulan>" is a frame, not an anchor (`arc_style._is_frame`). SYS-165 #361: an agenda repeating a future time ("minggu depan") is dropped. SYS-166 #363 (new, found while building SYS-165): "minggu depan"/"pekan ini" agendas were dropped as guesses. DBT-78 #362: QA's 5 survivors guarded and registered. All ready-for-qa.
- QA file 60/60; unit 3,344 passed (5 skipped); arc mutants 87/87 KILLED in a scratch copy; v4/v5/v6 metrics unchanged vs HEAD.

### SDE 2026-10-15 morning: SYS-161 re-run
- arcs-v6 (10-11): $0.1064, 4 arcs, 0 refusals; Polri in Sekilas, not an arc. Offline: v5 Polri claim passed on "Total ada 199" (2 of 24 articles) -> bare total dropped from `_TOTAL_OR_CHANGE`; unit 3,321; 6/6 sys161 mutants KILLED. SYS-161 ready-for-qa.

### QA audit 2026-10-15 (arc-guard rework, 3e8b90c/89eb879)
- Unit 3,320 pass; QA file `scripts/experiments/qa_2026_10_15/test_qa_arc_rework.py` 56/60 (4 red = SYS-164 send-back + SYS-165); dev mutants 76/76, QA mutants 11/16 by dev suites (5 -> DBT-78). Report: reviews/2026-10-15-qa-report.md

### Done
- Project state initialized (`.10x/`).
- Brainstorm: owner chose "close out the open QA/ops queue" with a QA verification pass first; design approved; spec at `.10x/specs/2026-10-04-qa-verification-pass-design.md`.

### In Progress
- QA: baseline done (unit 1,643 / integration 156 / 140 mutants, 0 survivors). Per-ticket checks next; scheduled-run evidence waits for the 07:00 crawl.

### QA audit 2026-10-04 (dev commits 74d2ca5..826730c)
- Unit 1,789 pass; 10/11 QA mutants killed. Nothing closed (no ready-for-qa handoff yet). Blocking: SYS-71 #219 (P2). Also SYS-72 #220, DBT-51 #221, DBT-52 #222 (P3). Report: reviews/2026-10-04-qa-report.md

### Pending
- Per-ticket verdicts (close / send back / stay ready-for-qa)
- `HANDOFF_2026-10-04.md` for dev
- Dev burn-down afterwards: OPS-20 (P1), OPS-38/SYS-68/SYS-67/SYS-65/SYS-69, SYS-63, P3s

### Blocked
- SRC-56 TEMPO: owner browser test (fingerprint block), source paused.
- OPS-36: owner must register the liveness job and approve the drill.

## Risks
- 2026-10-04 07:00 crawl is the first run of the bot UA, host pacing and retry changes across the fleet.
- Gemini free tier is 20 requests/day (OPS-20); gates extraction, audit and newsletter.

## Dev plan 2026-10-04 (spec: specs/2026-10-04-p1-p2-newsletter-fixes-design.md, ADR-001)
- [ ] OPS-20 #136 + SYS-68 #216 summarizer, accounting, docs
- [ ] Newsletter result for owner (needs DB-write approval)
- [ ] SYS-67 #215 clustering (measure, then fix)
- [ ] SYS-63 #204 boilerplate cleaner
- Not code: SRC-56 #205, SRC-03 #14

## SDE update 2026-10-04 (after QA feedback)
- [x] SYS-71 #219 (P2), SYS-72 #220, DBT-51 #221, DBT-52 #222 fixed and labelled `status: ready-for-qa`; #216, #215, #204 re-labelled with evidence (#204 waits for the 19:00 run).
- [x] Newsletter run for 2026-10-03: 94/94 summaries (a partial 2026-10-04 row was also written by mistake, see decisions/sde).
- [ ] SYS-73 #223 dry run (unblocked); OPS-38 #212 (date argument + schedule); #136 needs owner.
- Tests: unit 1,827 passed, integration 156 passed, 11 new/retargeted mutants killed.

- PM 2026-10-04: advised DeepSeek/SumoPod for the Knowledge Extractor after the SYS-39 bake-off; token estimate in decisions/product-manager/knowledge-extraction-provider.md.

- PM 2026-10-04: handed SYS-39 (extract all news on DeepSeek, peak guard) to SDE; see handoff.md.

## SDE update 2026-10-04 (evening, "do the rest of the tickets")
- [x] Ready-for-qa with evidence: DBT-50 #214, SYS-69 #217, SYS-65 #211, SYS-75 #225 (new, found by the SYS-73 dry run).
- [~] Code done, waiting on the owner: OPS-38 #212 (register the 12:00 job; time decision), SYS-39 #125 (ADR-003; bake-off DeepSeek 0.960 run-to-run, 0.85-vs-Gemini gate not runnable on the free tier; prod migration; provider switch), SYS-73 #223 (dry run reported; apply path not written).
- [ ] Not done: SYS-74 #224 (needs a new idea first), SYS-41 #127, SRC-34 #124, SRC-47 #157, SRC-42 #145, SRC-40 #134, SRC-39 #133 (policy umbrella), DBT-19 #69, DBT-22 #73, DBT-01 #20. Owner-only: SRC-56 #205, SRC-03 #14, OPS-20 #136 choice.
- Tests: unit 1,976 passed, integration 165 passed; 12+24+7+7+6+3 new mutants killed (SYS-65 7, SYS-69 6, OPS-38 12, SYS-39 24, SYS-75 7, DBT-50 3).
- **Production DB untouched.** `migrate_api_usage_tokens.sql` is applied to `newsaggregator_test` only; production needs it (after a backup) before any extraction or newsletter run on this code.

## Owner decisions 2026-10-04 (late evening), executed
- SYS-39 gate accepted on evidence; prod migration applied (verified backup first); newsletter job registered at 12:00 ("NewsAggregator Newsletter", first run 2026-10-05); SYS-73 repair per source, DETIK first, after QA closes SYS-75.
- Next dev: set `KNOWLEDGE_LLM_PROVIDER=openai` + schedule off-peak extraction (owner go on the date), write the SYS-73 apply path. Watch: first newsletter run 2026-10-05 12:00.

## Night push 2026-10-04: P1/P2 (CTO/PM decided, dev built, QA verified against the tickets' wording)
- **Closed by QA (17 + 2 decided):** OPS-35, OPS-37, SYS-71, SYS-72, SYS-67 (sent back once, fixed), SYS-68, SYS-63, SYS-69, SYS-65, SYS-75, SYS-76, SYS-77, SYS-78, SYS-20, DBT-50/19/22/53/54; SRC-03 won't fix (CTO), SRC-56 re-prioritised P3.
- **Ready for QA, waiting on scheduled runs:** OPS-20 #136 (P1) and SYS-39 #125 (first nightly extraction 2026-10-05 21:00), SRC-57 (3 runs), SYS-64 (7 days), SYS-66 (PIKIRANRAKYAT cooldown ~10-09), OPS-38 (3 digests from 10-05 12:00). OPS-36 #209 waits for the owner to confirm the two Telegram messages of the drill.
- **Live now:** extraction on DeepSeek (4 workers) - 5,992 articles, $1.98, KB 54 -> 10,006 entities; jobs registered: Knowledge Extraction 21:00, Newsletter 12:00, DB Liveness every 15 min. 80,355 articles pending (~4 nights); lower KNOWLEDGE_DAILY_COST_LIMIT_USD from 8 to 3 afterwards.
- **Filed by QA:** DBT-53, DBT-54, SYS-76/77/78, SRC-58 #231, OPS-39 #232. Open and not started: SYS-73 apply path (per source, DETIK first), SYS-74, SYS-41, SRC-34, SRC-47/42/40/39, SRC-58, OPS-39, DBT-01.
- Tests: unit 2,061 / integration 172; QA mutation runs in clean copies: 69 + 61 + 8 killed, 0 survivors; 270 registered mutants all match exactly once.

## 2026-10-05 06:20: body repair done (SYS-73 closed)
- All 24 sources with polluted bodies repaired 03:19-06:09 WIB, before the 07:00 crawl: 35,547 articles rewritten, 165,319 chunk rows and vectors replaced, 0 failed. Verified: dry run over 86,347 articles 0 changed; store check all 11 zero; DETIK 46,196 L2 rows = 46,196 vectors; counters recomputed; chrome in search results 10 -> 3 and 4 -> 0.
- Built for it: `repair_boilerplate_bodies.py --apply --source NAME` (backup, vectors, one SQL transaction, re-chunk with one FAISS flush per block, recount), 11 integration + 10 unit tests, 13 mutants killed. Runbook in OPERATIONS.md.
- DBT-55 (#233) found and closed: 6 unit tests failed on Mondays (the weekly audit day). Tests: unit 2,087, integration 183.
- PM 2026-10-05: newsletter 5-minute edition scoped (critique + UX copy + owner decisions); tracker #244, tickets SYS-80..84 (#236, #237, #239-#241), OPS-41..43 (#238, #242, #243). Not started; build order in decisions/product-manager/newsletter-5min-edition.md.
- Still waiting for scheduled evidence: #136 and #125 (first 21:00 extraction, which also re-extracts the 2,530 reset articles), SRC-57, SYS-64, SYS-66, OPS-38. Backups of the repair: 55 GB in `backups/` (24 x 2.1 GB), prune after a few days.

## SDE 2026-10-05: newsletter 5-minute edition (tracker #244)
- [x] Built: SYS-80 #236, SYS-81 #237, OPS-41 #238, SYS-82 #239, SYS-83 #240, SYS-84 #241, OPS-42 #242, OPS-43 #243; SYS-85 #245 (found while building). Commits 654a81e, 5dacec7, a90067e, 81f7483.
- [x] Replayed on 2026-10-04 / 10-03 / 09-28 (four runs; EXPERIMENTS.md 2026-10-05). Edition 869-949 words, 7 phone pages, document checks clean.
- [x] Owner decision: phone page 105x228 mm, a story may continue after its title + first sentence (OPS-42's <= 6-page target replaced).
- [ ] Missed targets, owner/PM: SYS-82 first-try 46-62% (target 90); after retry 92.7% on 09-28 (target 95); SYS-83 coverage 4/6 on 09-28 and one duplicate on 09-28. See decisions/sde/newsletter-5min-edition.md "Open".
- [ ] Owner: hand-check 20 stories (SYS-82), read one edition on the phone (SYS-83, OPS-42). QA: three scheduled 12:00 runs (OPS-43).
- Tests: unit 2,292 passed, integration 183 passed; newsletter mutants in qa_mutation_runner.py (results on the tickets).

## CTO 2026-10-05 (evening): edition decisions, owner aligned
- [x] Four decisions recorded in `decisions/cto/newsletter-5min-edition.md`: no non-finance quota (general briefing, finance first); judul ask 10 accept 12; the day's 6 largest stories guaranteed; word-overlap echo guard. SYS-82's 90% first-try target retired; cost criterion = newsletter <= $0.05/day.
- [x] Built in the same session (owner: "build it now"): commit 5fe7859; unit 2,302 passed.
- [x] Replay v5: after-retry 100 / 98.9 / 99.0%, 833-994 words, 6 largest stories 6/6 each day, no repeat after the echo refinement (776e6e9). 67 newsletter mutants killed. SYS-82 #239 and SYS-83 #240 ready-for-qa: all 9 tickets with QA.

## QA 2026-10-05 (night): newsletter 5-minute edition (tracker #244)
- **Closed:** SYS-81 #237, OPS-41 #238, SYS-84 #241, SYS-85 #245.
- **Sent back:** SYS-80 #236. The v5 re-render of 2026-10-04 again links "10 Saham Paling Babak Belur" under a Haji Isam headline, with a FORU bullet from it. The Done-when names exactly this link.
- **Held:**
  - SYS-82 #239: waits on the owner's hand-check of 20 stories.
  - SYS-83 #240: waits on the owner's phone read and the first scheduled run, and needs SYS-86 fixed.
  - OPS-42 #242: waits on the owner's phone confirmation.
  - OPS-43 #243: needs 3 scheduled 12:00 runs, the first on 2026-10-06.
- **Filed:**
  - SYS-86 #246 (P2): the echo guard hides distinct events.
  - SYS-87 #247 (P3): the number guard ignores the decimal position.
  - OPS-44 #248 (P3): a failed PDF upload leaves the reader promised a PDF.
  - SYS-88 #249 (P3): HTML entities in 311 headlines.
  - SYS-89 #250 (enhancement): the edition repeats the previous day's.
  - DBT-56 #251, DBT-57 #252, DBT-58 #253 (P3): test gaps found by mutants.
- **Release readiness:** the 2026-10-06 12:00 run can ship. Nothing blocks delivery, and the archive is unchanged in scope. Tracker #244 cannot close until SYS-86 and SYS-80 are fixed and the 7-edition success criteria are met.
- **Tests:** unit 2,303 passed; integration 183 passed. QA's own set: 44 passed, 5 failing on SYS-86/87. QA mutants: 49/57 killed (5 real gaps filed, 3 equivalent). Report: `reviews/2026-10-05-qa-report.md`.

## SDE 2026-10-05 (night): QA's tracker #244 findings fixed
- [x] SYS-86 #246 echo guard (468b75d, 41a3ab6): story_words; event words + a shared name; a one-sided name is never an event word; Title Case judul marks no names. Untuned days (09-24 partial, 09-25, 09-29, 09-30, 10-02): 1 wrong hide (dana pensiun), at the Done-when limit.
- [x] SYS-80 #236 (79c4586, c161ec3): subject check (a name or 2 judul words), refused on the first answer and demoted on the retry; numbers held to `terkait`. 10-04 re-render: no "10 Saham", no TVONENEWS link. After retry on the valid v7 days: 100% / 98.9%.
- [x] SYS-87 #247 numbers by value; OPS-44 #248 follow-up "PDF tidak tersedia"; DBT-56/57/58 tests; DBT-59 #254 (found: vacuous test) fixed.
- [x] SYS-88 #249 code done (ingest, page title, newsletter read path); backfill applied 2026-10-06 05:59 with the owner's approval: 2,410 rows, entity query 0, backup `backups/sys88_headlines_20261006_055952.json`. Ready for QA.
- Tests: unit 2,387 passed; integration 183 passed; 112 newsletter mutants (see ticket comments).
- **Blocker for 2026-10-06 12:00: the SumoPod prepaid balance ran out ~23:00** (owner 2026-10-06: not topped up; resolved by a top-up, no code change). The 21:00 extraction stopped (6,081/6,090, $2.04); the newsletter will get no summaries (headline lists, no edition) unless the balance is topped up first. The replays of this session spent part of it (~15 replayed days, roughly $0.2-0.3).

## SDE 2026-10-06: P3 bug burn-down (decisions/sde/p3-bug-burndown-2026-10-06.md)
- [x] SRC-58 #231: dead branches skipped (NXDOMAIN, hostless <loc>) or reported as gone (404, bad redirect). PIKIRANRAKYAT sitemap phase 147 s -> 50 s live. Ready for QA.
- [x] OPS-39 #232: orphaned crawl_log rows reported at 05:30 (per-task limit) and closable; the 5 production rows closed (owner approved). Ready for QA.
- [x] DBT-01 #20: requirements.txt = venv freeze; SitemapDTO.timestamp Optional. Ready for QA.
- [x] SYS-90 #255 (found): an int yyyymmdd was read as Unix seconds (193 articles with posted_at 19700823); fixed at the DTO, rows repaired (owner approved). Ready for QA.
- [ ] SRC-47 #157: owner-deferred 2026-09-25; re-measured read-only for the owner's re-decision.
- Tests: unit 2,434 passed; integration 187 passed; 21 new mutants killed.

## Ops 2026-10-06 (night): SumoPod key unblocked
- The key's own $5 "Max budget" (not the account balance) blocked every call 2026-10-05 ~23:00 -> 2026-10-06 22:28: the 10-06 12:00 newsletter went out as headlines only, and the 21:00 extraction did 0/8. The owner removed the cap ("the $5 budget is no more a constraint").
- Catch-up (owner chose both): 2026-10-05 newsletter rebuilt 22:29-22:42, 92/92 summaries, edition 931 words / 8 top stories / 0 hidden lines, message and edition PDF sent; extraction catch-up started 22:42 (log scheduled_extraction_2026-10-06_2242.log).

## QA 2026-10-06 (night): the P3 burn-down and the #244 fixes verified
- **Closed (12):** SYS-90, OPS-39, DBT-01, SYS-86, SYS-80, SYS-87, OPS-44, SYS-88, DBT-56, DBT-57, DBT-58, DBT-59.
- **Held:** SRC-58 #231, until the 2026-10-07 07:00 crawl.
- **Filed (4):** SRC-59 #260 (P2, INVESTORID news sitemap 404), SYS-91 #257, DBT-60 #258, OPS-46 #259 (P3).
- **Tests:** unit 2,434 / integration 187; mutants 84/84 killed (69 dev + 15 QA `qa1006_*`). Report: reviews/2026-10-06-qa-report.md.
- **Integration tests leak into the real Telegram outbox (OPS-46):** QA deleted the 10 test lines its own run queued.

## PM 2026-10-07: RAG search redesign is the next top priority (owner)
- Tracker #272 (label `priority: next`, new label `area: web`). 11 tickets:
  - bugs: SYS-92 #261 (P2), SYS-93 #262 (P2, security), SYS-94 #263 (P2), SYS-95 #264, SYS-96 #265, SYS-97 #266 (P3);
  - enhancements: SYS-98 #267, SYS-99 #268, SYS-100 #269, SYS-101 #270, SYS-102 #271.
- Build order and the full copy/prompt: decisions/product-manager/rag-search-redesign.md.
- Owner decisions open: SYS-98 provider (PM recommends DeepSeek via the shared Summarizer); SYS-102 mockup approval.

## Dev 2026-10-07: RAG search redesign (tracker #272), design + planning done
- Owner decision: SYS-98 answers on DeepSeek via SumoPod (`RAG_LLM_PROVIDER=openai`).
- ADR-005 accepted: answers through `Summarizer.complete()`, usage under `web:<model>` with its own daily cap, explicit answer states, two-step turns (sources first, then the answer), filters on DB metadata.
- Plan: decisions/engineering-manager/rag-search-redesign.md (mockup first for SYS-102's approval, then steps 1-11).

## Dev 2026-10-07: RAG search redesign built (tracker #272), phases 4-6 complete
- **Built (all 11 `status: ready-for-qa`):**
  - defects SYS-92..SYS-97 (#261-#266);
  - the answer: SYS-98 (DeepSeek, owner) and SYS-99;
  - copy, filters, look: SYS-100, SYS-101, SYS-102 (mockup approved by the owner).
- **Commits:** ceb73cf, d2b48d4. **ADR:** ADR-005.
- **Tests:**
  - unit 2,609 passed; integration 193 passed; RAG mutants 42/42 killed;
  - keyboard e2e 14/14 (headless Chrome over CDP).
- **Live:**
  - 10-question replay on DeepSeek, 10/10 clean, ~$0.0003-0.0004 per answer;
  - 1 question on Gemini;
  - warm-up 14.8 s; first retrieval 62 ms;
  - 8 screenshots (375/1280, light/dark).
- **Filed:** SYS-103 #273 (P3): FTS ANDs every question word, so it contributes 0-1 hits per question. Not started.
- **Reviews:** `reviews/2026-10-07-qa-report.md`, `reviews/2026-10-07-security-review.md` (local-only sign-off).
- **Owner:** restart the :8000 web app (one worker) to get the new page.

## Dev 2026-10-07: SYS-103 keyword search (ADR-006), design + plan
- Owner weighed Elasticsearch, then chose the IDF-weighted keyword match ("lets do that"): the problem is relevance, not speed.
- Design: decisions/architect/rag-keyword-search.md. df from `pg_stats.most_common_elems` (30 ms) plus exact counts for rare words.
- Plan:
  - [x] 1. `web/keywords.py` (terms, KeywordQuery, DocFrequency) + unit tests
  - [x] 2. `_fts_search` / floor / re-rank (`keyword_score`, `RAG_MIN_KEYWORD_COVERAGE`) + tests
  - [x] 3. integration test in `newsaggregator_test`
  - [x] 4. `sys103_*` mutants
  - [x] 5. replay (Done-when: fts on >= 8/10, BI decision in the top 5, < 400 ms) + EXPERIMENTS + OPERATIONS
  - [x] 6. ticket evidence, `status: ready-for-qa`

## Dev 2026-10-07: SYS-103 built (c69d34d), ready for QA
- **Done-when:** fts=20 on 11/11 replay questions (was 0-1); the BI-Rate decision at ranks 3-5; the unit test on the BI question.
- **Latency:** retrieval 108-358 ms warm; up to 1.3 s on cold Postgres pages (was 62-125 ms with an empty FTS).
- **Tests:** unit 2,655 / integration 198; 25/25 `sys103_*` mutants killed.
- **Open, not fixed:** no stemming ("suku bunga terbaru" → forecasts); opinion pieces holding every word can outrank news.
- **Owner:** restart :8000 to pick up both #272 and SYS-103.

## QA 2026-10-07 (evening): tracker #272 + SYS-103 verified independently
- **Closed (13):** SYS-92..SYS-103 (#261-#271, #273) on their Done-when; SRC-58 #231 on the 07:00 + 19:00 crawl notes.
- **Filed (8 + test gaps):**
  - SYS-104 #274 (P2): follow-ups retrieved without the thread.
  - SYS-105 #275 (P2): 1-word trailing chunks are semantic hubs.
  - SYS-106 #276 (P2): keyword-only hits never reach the top 5 (0 of 95).
  - SYS-107 #277 (P2): candidates ignore dates.
  - SYS-108 #278 (P3): the df cache keeps a 0.
  - SRC-60 #279 (P2): kumparan reader posts stored as news.
  - SRC-61 #280 (P3): kumparan chrome.
  - DBT-61 #281 (P3): integration tests vs the crawl's run lock.
  - Plus the `qa1007_*` test-gap ticket.
- **Tests:** unit 2,655; integration 198 (8 false failures while the crawl held the lock). Dev mutants 67/67 killed; QA mutants: see the report.
- **Held:** OPS-43 at 1 of 3 valid 12:00 runs (10-07); OPS-20/SYS-39 wait for tonight's 21:00 extraction. SRC-59 is still 404 and not worked.
- **Owner:** restart :8000 (it still runs pre-ceb73cf code).
- **Health:** the UI is done; retrieval quality (SYS-104..107, SRC-60) is the next work.

## SDE 2026-10-08: QA's retrieval findings fixed (ADR-007)
- [x] Ready for QA: SYS-104..108 (#274-#278), SRC-60 #279, SRC-61 #280, DBT-61 #281, DBT-62 #282, OPS-46 #259; found+fixed SYS-110 #284, DBT-63 #285; filed SYS-109 #283 (not fixed).
- [x] Owner-approved production writes: SRC-60 settle, SRC-61 KUMPARAN repair, SYS-105 re-chunk (pg_dump first).
- [ ] Owner: unblock the SumoPod key (401 since today; page answers, 21:00 extraction and 12:00 newsletter fail), restart :8000.
- [ ] QA: verify; watch the 19:00 KUMPARAN out-of-scope note.
- Details: decisions/sde/rag-retrieval-quality.md; handoff.md.

## SYS-109 #283 (chunks fit the encoder window): design + planning done 2026-10-08
- Owner: "design it and fix it directly after the design is finished".
- Measured (probe_encoder_window.py): 80-word windows late recall@1 0.137 -> 0.750, early 0.730 -> 0.753; MiniLM window raise and e5-base rejected.
- ADR-008; spec `.10x/specs/2026-10-08-sys109-chunks-fit-encoder-window-design.md`; DBT-64 #286 filed (mention FK indexes).
- Plan: decisions/engineering-manager/chunks-fit-encoder-window.md (7 tasks; production run overnight after the 19:00 crawl).
- [x] SYS-109 implementation done (b25dd36, 3aea301, 6ddae23): unit 2,765, integration 207, 7/7 mutants; production run next (dump -> migration -> `--all --apply --until 06:15`).
- [x] Production re-chunk done 2026-10-09 00:30. 100,466 articles, 0 failed; 737,682 L2 rows, 0 over 80 words; store consistency zero; late recall@1 0.020 → 0.360.
- [x] Found and fixed: SYS-111 #287 (`--until` past = today: deleted before stopping) and OPS-47 #288 (worktree teardown deleted 23 venv packages through the junction; repaired, `pip freeze` == requirements.txt).
- [x] Ready for QA: SYS-109 #283, DBT-64 #286, SYS-111 #287, OPS-47 #288.
- [ ] SYS-112 #289 (filed): re-tune the recency gate/floor on the windowed scores ("Menkeu sekarang", BI decision).
- [ ] Owner: restart :8000 (NEWS_L2 now 750k vectors, ~7.6 GB per web process); unblock the SumoPod key. The 21:00 extraction was skipped on 2026-10-08 (run lock).

## 2026-10-11: entity links (feature `entity-links`) -- Phase 0 brainstorm done, spec awaiting owner review
- Goal: links between KB entities -> listed companies exposed to news their price has not reflected; newsletter uses the links too.
- Spec: `specs/2026-10-11-entity-links-design.md` (owner decisions 1-9 inside). Evidence: EXPERIMENTS.md 2026-10-11.
- KB state 2026-10-10: 59,723/114,524 articles extracted (~3 nights left at ~20k/night, ~$6.8/night); 88.6k entities, 482k mentions, 125 aliases; heavy duplication (PGAS x17).
- Next: owner reviews spec -> Phase 1 (CTO/PM decisions, PRD non-goals updated) -> ADR -> tickets. Waiting on owner: price-DB access + 4 facts (adjusted? volume/value? suspension/board? existing calcs?).
- 2026-10-12 spec revision (owner said yes):
  - merge undo is exact (deleted duplicate mentions are kept in `entity_merges`);
  - `extract_links` runs a ~300-article pilot, and the 85% precision gate is checked on it before the ~$20 full pass;
  - new section "Production writes and their order": migrations A -> merge -> migrations B (the unique ticker index) -> link pass.
- 2026-10-12 tickets filed (owner: "raise tickets to do all those things first"): tracker #315; SYS-113..SYS-136 = #290..#313; OPS-48 = #314.
  - SYS-113 (docs: PRD non-goals, Phase 1 CTO/PM, ADR-009, Phase 3 plan) comes before any code.
  - SYS-120 PriceSource is blocked on the owner (DB access + 4 facts).
  - No code written yet.
- **Parked by the owner on 2026-10-12 ("leave it for now").** Resume at SYS-113 when the owner picks it up again.

## QA 2026-10-12: SDE's 2026-10-08/09 handoff + held tickets verified independently
- **Closed (24):**
  - SYS-105/106/107/108/109/110, SRC-60/61;
  - DBT-61/62/63/64, OPS-46/47;
  - OPS-43, OPS-20, SYS-39, SRC-57, SYS-64, SYS-66, SYS-70, OPS-40, DBT-51/52.
- **Sent back (2):**
  - SYS-104: a follow-up that changes topic retrieves the old topic, 5/5 pairs;
  - SYS-111: `repair_boilerplate_bodies` re-resolves `--until` after the deletes.
- **Held:** SYS-79 (no blip yet), SYS-82/83 + OPS-42 (owner reads), SYS-40 (owner + SRC-34).
- **Filed:**
  - SYS-137 #316, SYS-138 #317, DBT-65 #318, DBT-66 #319 (all P3);
  - **SYS-139 #320 (P2):** VIVA full_text killed at 1,200 s two runs in a row (last batch); 538 saved articles have no vectors.
- **Tests:**
  - unit 2,770; integration 210, run under a held real run lock;
  - dev mutants 116/120 killed (2 equivalents, 1 killed by the full suite, 1 stale and retargeted);
  - QA's 48 own tests (1 = the SYS-111 repro); QA mutants: 4 real gaps → DBT-66.
- **Owner:** the SumoPod key has been blocked since 10-11 (account budget $22.50 exhausted by extraction). The newsletter, extraction and search answers degrade until it is unblocked or topped up.
- Report: `reviews/2026-10-12-qa-report.md`.

## Ops 2026-10-12: SumoPod topped up
- The owner topped up twice; the balance is **$22.50**. The key works again: a test call returned 200 after the 401 "blocked" on 10-11.
- The 10-10 block was the prepaid balance running out ("Spend=22.5, Budget=22.5"), not a separate limit on the key.
- **Plan, at the measured $0.34 per 1,000 articles:**
  - `KNOWLEDGE_DAILY_COST_LIMIT_USD` stays at 8;
  - nights 10-12/13/14 extract ~20k each (`KNOWLEDGE_MAX_PER_RUN`), ~$20.5 in total, which clears the backlog (50,462 + new);
  - about $2 is left on 10-15. The steady cost after that is ~$1.20/day (~$36/month).
- **Owner decision (`decisions/cto/llm-budget.md`):** the project's LLM budget is ~$100, every article is extracted, and monetization is deferred.
- **Action due 10-15:** set `KNOWLEDGE_DAILY_COST_LIMIT_USD=1.5` in `.env` before the 21:00 run. The owner tops up "later": ~$2 is left on 10-15, so **a top-up is due by ~10-16** or the 10-17 newsletter fails.

## Ops 2026-10-12 08:30: SYS-139 quick relief
- The 07:53 Telegram showed VIVA FAILED (the second kill in a row), 4,198 vectorless chunk rows (528 articles) and STORE DIVERGENT 169. The 169 are VIVA's rejected sitemaps whose vector cleanup was lost with the kills. All one cause: SYS-139 #320.
- **Owner approved:** `.env` `SCHEDULE_SOURCE_TIMEOUTS=MEDIAINDONESIA=1500,KUMPARAN=1800,VIVA=1800`. The first run on it is 2026-10-12 19:00. The code fix (flush before the kill) is still open.

## Ops 2026-10-12 08:05: OPS-49 fixed (Postgres shared memory)
- The 05:30 filter-drift audit failed with "DiskFull: could not resize shared memory segment". That is Docker's default 64 MB `/dev/shm`, not the disk (20% used).
- **Owner approved the fix:**
  - backup `newsaggregator_20261012T010159Z.dump`;
  - `shm_size: 1gb` in `docker/docker-compose.yaml`;
  - container recreated (~40 s), counts identical.
- The audit was re-run: saved 0.95, rejected 0.78, no alerts.
- OPS-49 #321 is `status: ready-for-qa`.

## Senior-engineer audit 2026-10-12 (code quality, c69d34d..f7f8672)
- Unit 2,770 passed. Filed: SYS-140 #322 (P2, follow-up's earlier questions' first words become required name anchors), SYS-141 #323 (P3, similarity reads vs_l2 twice under reload; stale docstring), SYS-142 #324 (P3, overlap tail window), DBT-67 #325 (repair scripts import each other's privates). Report: reviews/2026-10-12-senior-code-quality-audit.md

## Dev 2026-10-12: QA + senior-engineer list (spec specs/2026-10-12-qa-senior-fixes-design.md)
Owner decisions: SYS-139 soft deadline only (ADR-011); SYS-104/140 LLM rewrite of follow-ups (ADR-010); SYS-137 delete queued stale chunks (prod write approved); SYS-138/112 soft week window + relevance gate (ADR-012).
- [x] SYS-111 #287 deadline resolved once (2ffdf28, ready-for-qa)
- [x] SYS-139 #320 soft deadline (84781b2, ready-for-qa; needs 3 scheduled VIVA runs)
- [x] SYS-104 #274 + SYS-140 #322 follow-up rewrite (f842ae7, ready-for-qa; restart :8000)
- [x] SYS-141 #323 (e12e8e9), DBT-66 #319 + DBT-65 #318 (4392b9f): ready-for-qa
- [x] SYS-137 #316 store check + drop script + prod write DONE 12:15-12:24 WIB (8b224ec, 7c1fdef): ready-for-qa
- [x] SYS-138 #317 week window (62296a2): ready-for-qa. SYS-112 #289 measured, not recency: back to QA/owner
- [x] SYS-142 #324 measured (5.5% tails); fix timing = owner decision
- [ ] DBT-67 #325 blocked on QA closing SYS-111 (include drop_oversized_queued_chunks.py)

## QA 2026-10-12 (second pass, afternoon): the dev's fixes verified on QA's own tests + held-out questions
Report: reviews/2026-10-12-qa-report-2.md; decisions/qa/qa-pass-2026-10-12b.md.
- **Suites:** unit 2871/5 skipped; integration 214/1 skipped.
- **Mutants:** 38/42 KILLED on the full unit suite. Every survivor is killed by QA's tests or ticketed.
- **Closed (8):** SYS-111, SYS-104, SYS-140, SYS-141, SYS-137, DBT-65, DBT-66, OPS-49.
- **Sent back:** SYS-138. On a thin week, the window leads with an off-topic card (2/10 held-out week questions: Danantara, Harvey Moeis), and Garuda loses on-topic cards.
- **Held:** SYS-139, its unit part verified with a real-worker kill test. It waits for 3 VIVA runs (19:00 tonight first).
- **Filed (P3):** SYS-143 #326, SYS-144 #327, SYS-145 #328, DBT-68 #329, DBT-69 #330.
- **DBT-67 #325 is unblocked** (SYS-111 closed).
- **Security:** no blocker (reviews/2026-10-12-security-review-2.md).

## Dev 2026-10-12 evening: QA second-pass list (spec: specs/2026-10-12-qa-second-pass-fixes-design.md, ADR-013/014/015)
Design approved by the owner. Order:
- [x] SYS-144 #327 -nya adverbs
- [x] SYS-143 #326 refusal/list check
- [x] SYS-145 #328 kept-thread (ADR-014)
- [x] SYS-138 #317 subject gate (ADR-013)
- [x] DBT-69 #330 three tests
- [x] DBT-68 #329 duplicate class + hygiene test
- [x] DBT-67 #325 store_repair module (ADR-015)
- [x] Live re-measurement, EXPERIMENTS.md, ticket evidence
- 6 are `status: ready-for-qa`; DBT-67 waits for 11 of its 13 mutants (run stopped by the host for low memory). The :8000 app was restarted at 20:40 after the crawl (live smoke ok). The DBT-67 mutants run after the 21:00 extraction. Commits 3c429a6 (bugs) and the DBT-67 commit. Mutants: 22 of 22 KILLED for the bug list (see the DBT-67 comment for its own run). Owner: restart :8000.

## Recheck 2026-10-12 ~20:50 (SDE, read-only)
- **The 19:00 crawl was not harmed** by the memory pressure from this session's test and mutant runs: 53 of 54 runs `completed`. VIVA full_text was `completed` 19:10-19:33 (no kill; the first of SYS-139's 3 runs, QA's call). Its only note is 52 transient HTTP 502s (cooldown-stamped).
- **Store after VIVA:** `chunks.embedding_id IS NULL` = 0 (VIVA 0); chunk rows of terminal sitemaps without an article = 0.
- **The one failure is INVESTORID's sitemap 404,** on every run since 10-06. That is the open SRC-59 #260, nothing new.
- **The 21:00 extraction started on time.** Recent full runs took 4-5 h, so it ends ~01:00-02:00.
- **The 11 DBT-67 mutants run after it,** or tomorrow before the 07:00 crawl. Then tear down `%TEMP%\mutwt` (junction first).

## Dev 2026-10-12 night: SRC-59, DBT-60, SYS-91 (spec: specs/2026-10-12-src59-dbt60-sys91-design.md; owner approved)
- [x] DBT-60 date rule (ready-for-qa)
- [x] SRC-59 INVESTORID sitemap_post.xml + id-segment placeholder hook (ready-for-qa; QA needs the 07:00 run)
- [x] SYS-91 repair script; NEWS_L1 dry run 88 CNBC 19xx + 4 TRIBUN empty
- [x] SYS-91 `--apply --all-mismatches` 01:30 10-13 (owner moved it up after the extraction finished, and approved the TRIBUN empties): L1 92 + L2 32 rewritten, backup `backups/sys91_ALL_20261012T182959Z`; scan 0 `19xx`/empty; ready-for-qa
- [x] DBT-67: 13/13 mutants KILLED, ready-for-qa

## QA audit 2026-10-13 (~02:45 WIB): dev fixes of QA's second pass + SRC-59/DBT-60/SYS-91
- Suites: unit 2963 / integration 223 (= dev). QA `test_qa_audit.py`: 53 pass, 24 fail (findings).
- Closed: SYS-138, SYS-143, SYS-91 (per-document diff vs `.bak`, 974,375 docs agree with DB), DBT-67, DBT-68, DBT-69.
- Sent back:
  - SYS-144/145: the held-out *-nya* adverbs regress kept topic switches on the served path, Sritex 4/5→1/5;
  - DBT-60: Decimal/numpy/'20260918.0' still become 1970.
- Held: SRC-59 (07:00 run), SYS-139 (1/3 runs, store check OK).
- Filed: SYS-146 #331, DBT-70 #332, SRC-62 #333, DBT-71 #334.
- Mutants: 21/24 unit (1 equivalent, 2 survivors → DBT-71) + 2/2 integration KILLED. Worktree torn down junction-first; venv intact.
- Report: reviews/2026-10-13-qa-report.md

## PM 2026-10-13 (evening): newsletter story arcs (owner: "too pointy, not storytelling, see the past weeks")
- Decision file: decisions/product-manager/newsletter-story-arcs.md. Owner decisions:
  - arcs inside the daily edition;
  - 3-4 deep stories within 5 min;
  - adaptive lookback ≤ 30 days;
  - importance-first selection;
  - look-ahead only when stated;
  - recommended scope;
  - **pure prose, no labels**.
- Research:
  - corpus probe (EXPERIMENTS.md 2026-10-13, `scripts/experiments/probe_story_arcs.py`): L1 vectors find real arcs for 4/6 of 10-12's leads; KB entities fail on concept stories and drift; no cosine floor separates thread from topic;
  - precedents: Axios, Semafor, NYT The Morning, Full Coverage/Particle, Indonesian "Kronologi".
- Next: principal architect (thread finder, arc writer, guards, replay harness, story memory as P1) → ADR → tracker + tickets → SDE. No code written.

## Architect 2026-10-13 (evening): newsletter story arcs designed, ADR-016 accepted, tickets filed
- Design: `decisions/architect/newsletter-story-arcs.md`.
  - In-edition arc stage: `thread_finder` over NEWS_L1 (already in memory at 12:00), then `story_arc` (1 call + retry, the model picks `alur`, code guards numbers/dates/subject/agenda), then a pure-prose render.
  - `NEWSLETTER_ARCS` default 0, so the output is byte-identical to today's.
  - No thread store; `_edition.stories` JSON is P1's input.
- Owner: approved, and chose "replace after the A/B, keep a switch".
- Tickets: tracker #336.
  - P0: SYS-147 #337, SYS-148 #338, SYS-149 #339, SYS-150 #340 (ship gate: arcs win ≥ 4/5 blind days).
  - P1: SYS-151 #341, SYS-152 #342.
- Found: the editor's rule check fell back on 2 of the last 6 days (10-08, 10-12). This is a known design fallback, not filed; SYS-149 rewrites those rules.

## 10x-team 2026-10-13 (~22:00): story arcs re-prioritised after the /deepen review (ADR-017)
- Filed:
  - DBT-72 #344 source_check (fixes SYS-153 #343);
  - DBT-73 #345 ask_json;
  - DBT-74 #346 newsletter-only setup (no NEWS_L2/e5-large at 12:00);
  - DBT-75 #347 plan/build split + typed Story.
- Re-scoped SYS-147..150 (dependencies, EditorPolicy in SYS-149, phone-PDF check in SYS-150); tracker #336 re-ordered.
- Order: DBT-72 → DBT-73 → SYS-147+DBT-74 → SYS-148 → DBT-75 → SYS-149 → SYS-150 (ship gate). P0 ≈ 6-7 dev sessions.
- ADR-017 accepted (amends ADR-016's in-memory premise). Decisions: staff-engineer/ and engineering-manager/newsletter-story-arcs.md.
- Phase: Planning Complete → SDE. No code written.

## SDE 2026-10-13 (night): newsletter story arcs built (tracker #336, ADR-016/017)
- [x] DBT-72 #344 source_check, fixes SYS-153 #343 (223352b): ready-for-qa.
- [x] DBT-73 #345 ask_json (130c1e3, f929ded): ready-for-qa.
- [x] SYS-147 #337 thread finder (d56551c): ready-for-qa.
- [~] DBT-74 #346 newsletter-only composition root (d56551c). Waits for:
  - the old-vs-new comparison, which needs memory headroom;
  - the 2026-10-14 12:00 log.
- [~] SYS-148 #338 arc writer (a26a6a5). Waits for SYS-150's ≥ 90% accepted.
- [x] DBT-75 #347 plan/build/generate + traces (0c4b8b6): ready-for-qa. The typed Story split out as DBT-76 #348 (EM call).
- [x] SYS-149 #339 EditorPolicy + arc stage behind NEWSLETTER_ARCS=0 (c1a8269): ready-for-qa. Owner: confirm "≥ 1 non-finance".
- [~] SYS-150 #340 replay harness (2dae824): the 5-day replay is running; then the owner's blind read.
- Arcs off is byte-identical (8 fixture days; the editor prompt too). The 10-14 12:00 run is today's edition on the new composition root.
- Tests: unit 3,090+; integration 225/1 skipped. Every new mutant killed (see the SDE file).
- **Incident:** a test overwrote `digests/2026-10-03.md`; restored from the pre-QA copy (`decisions/sde/newsletter-story-arcs.md`).
- 2026-10-14 ~00:00: SYS-150 replay 10-08..12 done.
  - Arcs 19/20 (95%), arc editions 755-856 words, 6/6 coverage every day, $0.60 at the peak price.
  - Repetition metric inconclusive (the matching rule; see SYS-151).
  - SYS-148 ready-for-qa.
  - The owner's blind read + hand-check are next (handoff.md).
  - Mutant worktree torn down; venv intact.

## QA 2026-10-14: owner's read of the arc replay -- arcs read as a chronicle
- Measured on the 5 replayed days: 69% of latar sentences date-led; 13/19 latar with ≥ 3 dates.
- Root cause: `story_arc.PROMPT` ("setiap fakta bertanggal", chronicle-style example). Research: `reviews/2026-10-14-arc-writing-research.md`.
- Filed: SYS-154 #349 (bug P2), SYS-155..160 #350..#355. SYS-157/158 land with SYS-154 (the trust bar).
- SYS-150's ship gate now waits on them; `NEWSLETTER_ARCS` stays 0.

## SDE 2026-10-14 (morning): arcs read as stories -- SYS-154..160 ready-for-qa (tracker #336)
- [x] SYS-160 #355: style metrics + `--compare` + `--metrics-from`. Baseline: date-led 72.3%, 14/19 latar ≥ 3 dates, tie 10/17.
- [x] SYS-154 #349 + SYS-155 #350: prompt and narrative example; the timeline shows each item's relative phrase.
- [x] SYS-156 #351 (`style`), SYS-157 #352 (relative time), SYS-158 #353 (ordinals), SYS-159 #354 (tie, word families).
- Final replay (702386c): 18/20 accepted; date-led 7.8%; 0 latar ≥ 3 dates; tied 17/17; $0.60 at peak.
- Unit 3,243 passed; 55 mutants killed.
- [ ] Owner: the 3-way re-read (`digests/preview/arcs-v5/<date>-compare.pdf`) and the blind A/B (`-X/-Y.pdf`, `key.json`). `NEWSLETTER_ARCS` stays 0.
- Still open from before: DBT-74 #346 (12:00 log + old-path comparison), SYS-150 #340 (the owner's A/B).

## QA 2026-10-14 (afternoon): audit of SYS-154..160 (report: reviews/2026-10-14-qa-report.md)
- **Closed:** SYS-155 #350, SYS-156 #351, SYS-159 #354, SYS-160 #355.
- **Sent back:** SYS-157 #352 ("tiga pekan lalu" -> "pekan lalu"); SYS-158 #353 (one-word record key, "N kali berturut-turut", collectives after verbs).
- **Held:** SYS-154 #349, until the owner's 3-way read on arcs-v5.
- **Filed:** SYS-161 #356 (P2 Polri running total), SYS-162 #357, SYS-163 #358, SYS-164 #359, DBT-77 #360.
- **Evidence:**
  - unit 3243 passed;
  - QA mutants 32/34 KILLED (1 equivalent, 1 -> DBT-77);
  - gates reproduced: 7.8% date-led, 0 with >= 3 dates, 17/17 tied, 18/20 accepted.
- **Next:**
  - SDE: SYS-157/158 rework, SYS-161, then the P3s;
  - owner: 3-way read + blind A/B on arcs-v5. `NEWSLETTER_ARCS` stays 0.

## SDE 2026-10-15 (early morning): QA rework of the arc guards
- [x] Ready for QA: SYS-157 #352, SYS-158 #353 (both reworked), SYS-162 #357, SYS-163 #358, SYS-164 #359, DBT-77 #360. Commits 3e8b90c, 89eb879.
- [~] SYS-161 #356: guard + prompt + tests + 5 mutants done; the 10-11 re-run is held until the SumoPod top-up (balance ~$0-2; the 12:00 newsletter depends on it).
- Tests: unit 3,320 passed; QA's arc file 83/84 (one fixture issue, explained on #353); 76/76 arc mutants KILLED.
- Ops: `KNOWLEDGE_DAILY_COST_LIMIT_USD` set 8 -> 1.5 in `.env` (owner decision for 10-15).

## 2026-11-15 (evening): PM, arcs-live decision
- [x] Owner: arcs go live soon; ADR-031 stays; SYS-196 (#426) held behind a 2-week live watch.
- [ ] Dev: SYS-89 (#250), then SYS-151 (#341). [ ] QA: SYS-207 (#471) residual ruling.

## 2026-11-29 (night, after QA): PM, owner answers on OPS-63 and SYS-256
- [x] QA: SYS-253, SYS-254, SYS-257 PASS (closed). OPS-63 and SYS-256 held on their owner ACs.
- [x] Owner: SYS-256 AC4 = release the floor build ticket; OPS-63 AC5 = next gate run is n=400, pass at 370, curtailed at the 31st failure.
- [ ] QA: re-run OPS-63 and SYS-256 (AC5/AC4 answered on #543/#544). [ ] PM: file the floor build ticket after SYS-133 passes QA. [ ] SDE: SYS-258 (needs dev B file from SYS-257, now present).

## 2026-11-30: PM, SYS-258 dev result
- [x] SDE: SYS-258 built and run (3 runs, $1.24): E1b KILL for both arms; ready-for-qa (red 0b34809, work 887f01f).
- [ ] QA: SYS-258 (re-run reproduces from caches; AC5 is the owner's). [ ] Owner: AC5, floor alone or story unit (PM recommends floor v0 + a bounded story-unit experiment). [ ] PM: $0 recount on cached v2 frames, then ticket the story-unit experiment if the owner agrees.

## 2026-11-30 (later): PM, owner chose option 2 on SYS-258 AC5
- [x] PM: $0 recount (frames give no story-grouping rule). [ ] Architect + CTO: design E4 (story unit, new `story` panel task + calibration, fresh draw, <= $2). [ ] PM: file E4 tickets after the design. [ ] PM: file the floor v0 build ticket after SYS-133 passes QA. [ ] QA: SYS-258.

## 2026-11-30 (evening): PM, SYS-258 passed QA
- [x] QA: SYS-258 PASS (closed). [x] SYS-133 closed, floor v0 gate cleared. [ ] Architect: floor v0 design (salience cut, storage, page, live purity check) -> PM files it P1. [ ] Architect + CTO: E4 design -> PM files P2.

## 2026-11-30 (evening): architect, floor v0 and E4 designed
- [x] Architect: ADR-038 floor v0 (proposed) and E4 design in `.10x/decisions/architect/entity-timeline.md`.
- [ ] Owner + CTO: accept ADR-038 (key-day display, 8,301-entity build, salience constants are proposals); CTO rules on the pair-judge/panel independence for E4. [ ] PM: file floor tickets A (build) and B (page) P1, then E4a (STORY panel task + calibration) and E4b (cold run, fresh draw C) P2.

## 2026-11-30 (night): architect, owner chose ADR-036
- [x] Architect: ADR-038 withdrawn, E4 dropped, ADR-036 status updated, acceptance proposed (architect/entity-timeline.md, section 2026-11-30 night).
- [ ] Owner: confirm the acceptance numbers (LB >= 0.80 on a fresh draw, labels 0.95, weekly live monitor with a 0.75 off switch). [ ] CTO: judge independence for the pair judge; history budget. [ ] PM: file the build lane (a)-(d) after confirmation, with the SYS-252 arm measured on dev B in (a).

## 2026-11-30 (night, later): architect, owner confirmed the acceptance
- [x] Owner: acceptance confirmed (LB >= 0.80 on 200 fresh moments; labels 0.95; weekly monitor, off switch at 0.75). [x] Architect: five build tickets T1-T5 outlined (architect/entity-timeline.md).
- [ ] PM: file T1-T5 in order. [ ] CTO: pair-judge/panel independence (non-blocking; default reports glm-only beside the strict AND).

## 2026-11-30 (night, later): CTO, judge independence ruled
- [x] CTO: pair judge vs panel independence: no third-family judge now (measured: glm 91/100 and 178/200 pure against deepseek 88 and 180; agreement 95-96%). Monitor reports each judge beside the strict AND; trigger: gap > 0.05 two weeks running or calibration lost.
- [ ] Owner: read the SumoPod balance before T5's history run (condition). [ ] PM: file T1-T5 (T5 AC2 gains the balance condition).

## 2026-11-30 (night, later still): PM, build lane filed
- [x] PM: SYS-259..263 (#549-#553) filed in order; SYS-259 `status: ready-for-dev`. No unrun ADR-036 tickets existed before.
- [ ] Dev: `/implement-issue SYS-259`. [ ] Architect: two open items (SYS-262 live check vs history order; dev B reuse for SYS-260 AC4). [ ] QA/owner: #542 (SYS-255) still `ready-for-qa`. [ ] Owner: SumoPod balance before SYS-263 AC2.


## 2026-12-02 (PM): scraper-scope ticket
- [x] PM: chose SRC-39 #133 as the single scope ticket; SRC-34 #124 recommended closed as superseded (decisions/product-manager/scraper-scope.md). No GitHub change.
- [ ] QA/owner: close SRC-34 with a pointer. [ ] Owner: extraction-budget headroom, then release the IDNTIMES/SUARA widening tickets. [ ] PM: file them via /write-ticket when released.
- [x] PM: filed SRC-73 #571, SRC-74 #572, SRC-75 #573, SRC-76 #574 (not released). [ ] Owner: release order; GLM migration ticket?

## 2026-12-02 (QA): SRC-34 closed
- [x] SRC-34 #124 closed not-planned (superseded by SRC-39); SRC-77 #575 filed (LIPUTAN6). [ ] CLAUDE.md / PRD.md:20 still cite SRC-34.

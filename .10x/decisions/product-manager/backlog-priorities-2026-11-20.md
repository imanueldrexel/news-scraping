# Backlog priorities, 2026-11-20

Context: QA of 11-20 closed SYS-118, SYS-119, SYS-121, SYS-212 and SYS-215. SYS-213 is `status: qa-failed` on AC3: blocker #489, `listed_companies.sector` is empty (944/0). The ready-for-dev and ready-for-qa queues are both empty.

## Released to dev (owner, 2026-11-20): labelled `status: ready-for-dev`
1. SYS-216 (#485). Load IDX-IC sectors. AC1 (owner source) is met: `data/idx_ic/`, rule in EXPERIMENTS.md 2026-11-20 (Route 1 + 7 overrides + 6 fills = 944/944). It clears #489. AC4 is a production write: backup + owner approval.
2. SYS-217 (#486). Kejaksaan is a custodian, not a controller (owner decision 11-20). Today it joins 8 unrelated issuers into group #4.
3. SYS-219 (#488, P2 bug). Listed-company holders are resolved to their issuer. WEGE and WTON are missing from WIKA's group.

**Why all three before G1:** SYS-213 forbids tuning on the backtest. The groups have to be correct before AC3 runs. A rerun after fixing them would be a second look at the same data. This is also the no-bug-carryover rule: SYS-219 sits on the group path that G1 reads.

**Production:** SYS-217 AC3 and SYS-219 AC3 share one re-ingest of the 2026-10-30 KSEI file, with one backup and one approval. Then QA re-runs SYS-213 AC3 (round 2, B1 only). No SYS-213 code change is expected.

**Success:** SYS-213 AC3 writes a report on production with sectors on at least 95% of companies, no group through Kejaksaan, and WEGE/WTON in WIKA's group. Then the owner makes the G1 call (AC4).

## Not released, and why
- SYS-218 (#487): it is done alongside SYS-125 (M2, behind G1), as its own Out of scope says.
- SYS-208 (#472): re-measure first (unchanged from 11-19).
- SYS-210/211, SYS-196: triggered by the arcs live watch.
- M2+ (SYS-122..136, SYS-214, OPS-48): behind G1. P3s and tech debt: after M1.

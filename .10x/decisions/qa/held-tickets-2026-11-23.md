# Held tickets after ADR-035 (QA with PM and CTO, 2026-11-23 evening; owner decided)

| Ticket | QA finding | Owner decision | Result |
|---|---|---|---|
| SYS-226 #498 | AC3 decided and in force (0/80 candidate pairs merged, apply reads no tie-break output) | none needed | **PASS, closed** |
| SRC-47 #157 | AC3 waited on a random listing (0.7%, none in 5 runs); a replay over the 575 stored soft-host URLs tests the same chain | AC3 -> read-only replay | **PASS, closed** (575/575 deny; fix-reverted mutant 0/575) |
| SYS-225 #497 | the 300-sample gate fails 55% of the time at the measured 3% error and undid all 261 groups | judge every merge, undo only the wrong/unsure ones | ready-for-dev after OPS-53 (+ per-merge undo) |
| SYS-135 #312 | the definition check is the code's own rule (tautological, QA 11-21 note) | add: each member's week mention is from an article naming it (name, alias or ticker) | ready-for-dev after SYS-229/230/231 |
| SYS-227 #499, SYS-228 #500 | AC4 at run 1 of 3; runs are automatic | keep 3 runs | ready-for-qa; QA checks after the 11-24 21:00 run |

Lessons
- A rewritten AC gets the same scrutiny as code: compute its pass probability at the measured rate before freezing it, and ask whether it can fail at all.
- A gate that reverts a whole batch for a few bad items is the wrong shape when items can be fixed one by one.
- A run AC that waits on a rare event can be replaced by a replay over the stored instances of that event, plus the existing test of the downstream step.

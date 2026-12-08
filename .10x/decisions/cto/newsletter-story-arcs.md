# CTO: newsletter story arcs

## 2026-11-16: SYS-151 (#341) story memory stays the go-live gate; AC4 failed on the Gibran replay

**Evidence** (EXPERIMENTS.md 2026-11-16, both replays; neither was on #341 or in the QA ledger before this):
- 10-08..12 (`digests/preview/arcs-sys151`, $0.69): no story ran across days, so the repetition share is n/a. 18 refusals with memory vs 28 without.
- 11-09..13, Gibran resignation (`digests/preview/arcs-sys151-gibran`, `--seed 2`, $0.75): the repetition share is **0.333 with and without memory** (1 of 3 sentences). Refusals were **29 with memory vs 26 without**. Memory matched on 1 of 4 days (11-13).

**Owner decisions (2026-11-16):**
- **Memory must work before `NEWSLETTER_ARCS=1`.** The go-live order of 2026-11-15 (PM file) stands. "Take memory off the gate" and "drop memory" were declined.
- **AC4 owner read: FAIL** on the Gibran window. It is over 30%, and memory gave more refusals than no memory. The 10-08..12 window is not accepted as evidence: it never exercised the line.
- **AC2 changed (owner, 2026-11-16):** the repeat guard refuses when **any `latar` sentence** shares >= 60% of its content words with the previous edition's `latar`. The old whole-latar wording let the Gibran restatement ("desakan menguat sejak putusan MA") through. This matches the ticket's original proposal.

**Dev scope, last round (QA round 3 of 3):**
1. Find out why memory found no previous edition on 11-10..12. The check is free, with no LLM call: compare each day's timeline ids against the previous edition's `terkait_ids`. If `terkait_ids` overlap is the wrong same-story signal, that changes AC1 and goes back to the owner. Dev does not route around it.
2. Make the guard check each sentence (new AC2). Add new `test_ac2_*` tests; the red tests from 5d31083 are kept.
3. Re-run the Gibran replay: same dates and `--seed 2`, ~$0.75, with the cost stated first.

**Success criteria:** AC4 as written, on 11-09..13:
- the repetition share is <= 30%;
- refusals with memory are no higher than without;
- there are no new unattributed facts;
- the owner reads the result. n = ~3 comparable sentences, so the owner reads it rather than trusting the ratio alone.

**Trade-offs accepted:** arcs go live later (days); ~$0.75 more SumoPod spend. If round 3 fails, SYS-151 goes to needs-decision (ship with follow-ups / rescope / close).

**Reversibility:** a two-way door. Nothing reaches readers until the flag is on.

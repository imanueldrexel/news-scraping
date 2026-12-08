# Quality judging without hand checks (2026-11-23)

**Owner ask:** "i dont wanna do hand check now and then. please do research before you do the work."
**Decision (owner aligned 2026-11-23):** option 1, no new hand checks ever. Full record: ADR-035.

## Research (what decided it)
- Burden: 7 of 38 tickets since OPS-50 had an `owner` AC, each a 50-1,250 row labelling job; 4 held QA on 11-23.
- Root cause: SYS-226 and SYS-228 v1 were built before their bar was measured, then failed at the hand check.
- Delegate drift: G2 142/150 (kappa 0.89) vs owner; rail spot check 40/50, 9 of 10 disagreements lenient
  (noise 0.14 delegate vs 0.26 owner). Full delegation without an anchor is not safe.
- Literature: PPI and confidence-driven inference (a small human set corrects many model labels with valid CIs);
  Trust or Escalate (calibrate once on a small set, guarantee agreement); self-preference bias (judge from another
  family); MT-Bench (~80% judge-human agreement, about human-human).
- Conservative bound arithmetic (one-sided 95% Wilson): precision >= 0.95 needs <= 1 error in 100, <= 8 in 300;
  97/100 does not pass (bound 0.073).

## Decision
1. Factual bars are `live:` scripts ($0).
2. Semantic bars: OPS-53 #509 judge panel (DeepSeek + Gemini), strict combination, calibrated on the owner's
   existing labels (rail 50, G2 150) at >= 0.90 agreement, `delegate-anchored` printed where no owner label
   exists, pass at the Wilson bound.
3. Research before the build: a quality bar is measured on dev draws before the build ticket is released
   (write-ticket rule 8).
4. The owner decides and flags ad hoc; never labels. `owner` ACs only for decisions (write-ticket rule 3).

## Applied to the four held tickets (owner-approved AC changes, 2026-11-23)
| Ticket | Change | State |
|---|---|---|
| SYS-135 #312 AC4 | `live:` `sys135_terkait_lines.py --check 50`: group + week mention **from an article naming the member** (evening change) | ready-for-dev, after SYS-229/230/231 |
| SYS-225 #497 AC4 | OPS-53 panel judges **every** merge; each wrong/unsure merge undone on its own (evening change; the 300-sample gate failed 55% at 3% error) | ready-for-dev, after OPS-53 |
| SYS-226 #498 AC3 | decided: the pilot fails (0.875); no tie-break merge reaches the apply | PASS, closed |
| SYS-228 #500 AC5 | decided: v1 fails; rail continues as v2 (SYS-234), same_story stays the fallback | ready-for-qa (AC4 runs) |

## Trade-offs accepted
- The panel may be more lenient than the owner. Mitigations: strict combination, conservative bound, calibration
  floor, ad-hoc owner flags. Everything is reversible (`--undo-batch`, `ENTITY_RAIL=same_story`).
- Merges have no owner anchor: `delegate-anchored` until the owner flags rows.
- Larger samples (~300) per semantic bar; judge calls are cheap.
- Not re-opened: rail v2's held-out 0.130 (delegate labels, kept by the owner's revert a34dabf). Under the owner
  reading it was 0.265; if the panel's rail calibration (OPS-53 AC4) shows the delegate-style leniency, the owner
  decides whether rail v2 is re-measured.

## Success criteria / review point
- No ticket waits on an owner label after OPS-53 lands; no new `owner` AC for labelling.
- Review on the first owner flag that contradicts a passed bar, or OPS-53 AC4 agreement < 0.90 on the rail.

## 2026-11-23 (night): D1, D5, D3 -- DECIDED (owner approved the CTO recommendation as written)
Context: PM file `../product-manager/quality-judging.md`. D2 is decided: the second judge is glm-5.3-flash through
SumoPod, OPS-54 #512.

### D1 -- SYS-135 AC4 count (two-way door, light rigor)
- **Recommendation:**
  - check every Terkait line that exists, `PASS` at >= 90% holding (a), (b) and (c);
  - at least 5 of the lines must be printed by the code (editions from 2026-11-24, read from their stored stories);
  - command: `--check all --min-printed 5`.
- Why: 50 was a hand-reading sample size. A $0 script checks the population. Only (c) is untested today, and 5 lines printed by the code test it.
- Alternatives: >= 10 printed (~12-22); keep 50 (~mid-March 2027); paid replays (~2,200 calls for <= 7 lines, not editions readers got).
- Trade-off: a small population (~15 lines), so one bad line is ~7%.
- Review if: (c) mismatches on any printed line, which is a code bug and gets its own ticket.

### D5 -- the calibration gate must reject a rubber stamp (rule change; reversible, moderate rigor)
- **The problem, with numbers.** On the 180 merge anchors (167 correct, 13 wrong), a judge that always says "correct" agrees on 0.928 >= 0.90. It passes today's gate, then prunes nothing. On the rail's 50 rows, "always ok" agrees on 0.84.
- **Recommendation (OPS-55):** calibrated means all three of:
  - agreement >= 0.90;
  - Cohen's kappa >= 0.60 (an always-same judge scores 0);
  - the panel finds >= 3/4 of the failing-label anchors, of which there are >= 10.
  - Each number is printed, and the refusal stays `uncalibrated`.
- Why recall too: kappa alone passes a panel that finds 7 of 13 wrong merges with no false flags (kappa 0.68). For a prune, the point is to find the wrong merges.
- Merge anchors: SYS-225's 100 + SYS-226's 80 = 180, 13 wrong, all delegate (`delegate-anchored`).
- Consequence accepted: the rail has 8 owner `noise` rows, so it stays uncalibrated until owner flags bring it to 10. That fits D4 (no rail bar is scheduled).
- Alternatives: kappa alone (weaker, above); prediction-powered inference (sound, but heavier than needed at 13 negatives).

### D3 -- SYS-225 `--prune` on production (writes prod; each step reversible: high rigor on the gates, not the decision)
- **Recommendation: pre-approve the write, gated in this order:**
  1. OPS-54 and OPS-55 have landed, and the merge task calibrates under D5 (else stop: back to the owner).
  2. Per-merge undo is built, with an integration test on `newsaggregator_test`: one merge is restored exactly and the group's other merges stay.
  3. `scripts/backup_db.py` dump, verified.
  4. `--prune --dry-run` on prod: it lists the merges to undo, and the count goes in the ticket.
  5. The real run, outside the 21:00 extraction window (extraction writes `entity_mentions` and resolves through aliases).
  6. A second run undoes nothing, no remaining merge joins Prabowo Subianto with Listyo Sigit Prabowo, and AC5 completeness is re-measured (>= 0.85; 0.954 now).
- Expected effect: the strict combination undoes some correct merges too (each disagreement is an undo). If ~5% of the correct ones are flagged, that is ~37 of ~733, and a re-merge later is possible. The ~3% wrong ones (~23) are mostly caught. Completeness has a 0.10 margin.
- If calibration fails: keep batch 1 (it passed AC5 at 0.954) and undo the 3 merges known wrong (Jamdatun, Kejaksaan RI -> Kejaksaan, Kepolisian -> Polri) by per-merge undo. The owner decides SYS-225 AC4.
- Alternatives: the whole-batch undo (loses 261 groups and the completeness gain); do nothing (3% wrong merges stay on the entity pages).


## 2026-11-24: D6 -- SYS-225 AC4 after gate 1 failed -- DECIDED (owner approved A + C, 2026-11-24)
Context: the panel's `merge` task did not calibrate (agreement 0.889, kappa 0.418, recall 9/13; EXPERIMENTS 2026-11-24).
It is too strict and too blind at once: on the batch it would undo ~10% of the correct merges (~75) and still miss ~1/3 of the wrong ones.
- **Recommendation: A now, C before batch 2.**
  - **A (now): the D3 fallback, plus a scripted AC4.** After a verified backup, undo the 3 merges rated wrong (merged ids 428722 Jamdatun, 33652 Kejaksaan RI, 4146 Kepolisian). The owner rewrites AC4 so a script can check it: each merge is undone on its own (the group's other merges stay), its names no longer alias the survivor, no merge joins Prabowo Subianto with Listyo Sigit Prabowo, and AC5 still holds. Dev needs a small `merge_entities.py --undo-merges BATCH ID,...` (run lock, outside 21:00) on top of `undo_merges`.
  - **C (a new ticket, before batch 2 is released): give the merge judge anchors it can be graded against.** Build constructed wrong merges from rules that are true by construction (unit ~ parent: "X (Jam*)", "Direktorat ... X"; generic noun ~ institution; two people with the same surname), add them to the 13 delegate negatives, and recalibrate under D5. If it calibrates, run `--prune` on batch 1 and gate batch 2 with it. If it does not, batch 2 runs on the rules alone with the residual stated.
- Why: batch 1 is live and passed AC5 (0.954). The estimated residual is ~20 wrong merges of 756 (3/100 sample, Wilson upper 7.3%, so <= ~52). Kepolisian -> Polri alone moves 907 mentions, some of them about foreign police, and resolve-on-write (SYS-227) would keep routing through those aliases. No instrument today can check "every merge correct" honestly; tuning the guide on the 180 anchors would grade its own answer key.
- Alternatives: B, use the panel as triage (flag ~75, Claude rates them, undo the ones rated wrong): that is a delegate hand check under another name, and delegate drift is documented as lenient. D, undo the whole batch: loses 261 groups and the completeness gain. E, prune anyway: about 3 wrong undos for every right one.
- Trade-offs accepted: ~20 wrong merges stay on the entity pages until C lands. Every one can be undone on its own later.
- **Applied 2026-11-24:** SYS-225 #497 AC4 changed (undo 428722, 33652, 4146 via `merge_entities.py --undo-merged`; D3 gates 3-6 still apply), `status: ready-for-dev`. C filed as OPS-58 #523 (constructed negatives: different ticker, different QID, surname-only persons; generic-noun/unit negatives left out, as no key makes them true), `status: ready-for-dev`.
- **Review point:** OPS-58's result. If it calibrates: prune batch 1, then gate batch 2. If it does not: the owner decides batch 2 on the rules alone. Watch per-rule recall against the delegate-13 recall: constructed negatives may be easier than real ones.

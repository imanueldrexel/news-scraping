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

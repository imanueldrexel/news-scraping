# Backlog priorities, 2026-11-15

Context: no `ready-for-dev` label exists under OPS-50 (dev picks by priority; only `status: ready-for-qa` is a queue). On 2026-11-15 the QA queue is drained: #342 (SYS-152) is the only ready-for-qa ticket and it is HELD on an owner reading of AC4. 56 open issues.

## Order
- Owner, now: SYS-152 (#342) AC4 -- is 90% the gate-attributable rate (90% live / 85% replay) or all arcs (63%)? Closes SYS-152 and the arcs tracker #336 path.
- P1 dev: SYS-204 (#462), SYS-205 (#463), SYS-207 (#471, 'keputusan BI' 0/3), SYS-112 (#289, only open P2 bug: re-verify first).
- P1 dev, after #342 decision: SYS-151 (#341) + SYS-89 (#250) edition repeats; SYS-196 (#426) lexicon vs. closed word lists.
- Date-gated: SYS-200 (#430) natural-set top-up ~2026-11-17, then SYS-199 (#429) promotion decision.
- P2: OPS-18 (#123) filter drift audit; SYS-41 (#127) vector-store capacity; SRC-47 (#157); SRC-56 (#205) TEMPO retire-or-fix.
- P3 hygiene: SYS-142 (#324), DBT-74 (#346), DBT-76 (#348), SYS-74 (#224).
- Parked: entity-links programme #315 (SYS-113..136, OPS-48; SYS-120 needs the owner's price DB), SYS-180 (#379, after SYS-152), SYS-150 (#340) until the arcs flag decision.
- Verify-then-close (probably stale): OPS-38 (#212), SRC-34/39/40/42 (#124/#133/#134/#145), trackers #25 #56 #244 #272.

## Update (later, owner)
- Arcs go live soon. Dev order now: SYS-89 (#250) first (live edition, no paid replay), then SYS-151 (#341), then the flag flip with QA reading arc editions for 2 weeks.
- SYS-196 (#426): held behind that watch (trigger in newsletter-story-arcs.md). ADR-031 stays. Not released to dev.

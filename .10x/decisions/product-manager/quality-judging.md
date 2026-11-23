# Quality judging: the four decisions after the 2026-11-23 night dev run (PM + CTO proposal, awaiting owner)

**Problem:** ADR-035 replaced owner hand checks with scripts (factual bars) and the OPS-53 judge panel (semantic
bars). The first live runs show three problems:
- SYS-135's factual bar asks for more lines than exist;
- the panel's second judge (Gemini free tier) does only 20 items a day;
- the panel disagrees with the owner's rail labels (0.52, partial).

Four tickets wait on the owner.

## Facts the recommendation rests on (2026-11-23 night)
- **SYS-135 AC4:**
  - `--check 50` finds 10 lines, and all 10 hold.
  - Lines arrive at ~0.35 a day, so 50 is reached in ~mid-March 2027.
  - The lines are already live: NEWSLETTER_ARCS=1 editions print them at 12:00.
- **Gemini gemini-2.5-flash on the free tier:**
  - 20 requests a day and 5 a minute.
  - Paid list price $0.30/M input, $2.50/M output. A rail call is ~940 in and ~1,220 out (mostly thinking), ≈ $0.0033.
  - SYS-225's ~756 merges plus ~180 calibration rows would cost ≈ $3 paid, or ~47 days free.
- **Rail calibration (23 of 50 owner rows):**
  - Agreement 0.522, kappa −0.115. DeepSeek alone 0.70.
  - Of the 11 disagreements: 3 lenient (both judges `ok`, owner `noise`), 5 from the strict combination, and 3 from Gemini no-answers (fixed: now unjudged).
  - ADR-035's review point ("OPS-53 AC4 agreement < 0.90 on the rail") is triggered.
- **The calibration gate can be passed by a rubber stamp.**
  - Merge anchors (SYS-225 delegate check): 97 correct, 3 wrong. A judge that always says "correct" scores 0.97 ≥ 0.90.
  - On the rail (42 ok, 8 noise), "always ok" scores 0.84.
  - Agreement alone cannot tell a judge from the base rate.
- **The LLM budget is ~$100 on SumoPod; monetization is deferred.** SumoPod also serves Gemini, GPT, Claude and Qwen models on the same key (GET /v1/models, 2026-11-23).

## Recommendations
| # | Decision | Recommendation | Why |
|---|---|---|---|
| D1 | SYS-135 AC4's 50 lines | **Change N:** check every line that exists, ≥ 90% hold, with at least 5 lines printed by the code from 2026-11-24 (so that (c) is tested on real output). | 50 was a hand-check sample size. A $0 script checks the whole population. Waiting to March verifies nothing more, while the feature is already live. ETA ~2026-12-08 (5 lines / 0.35 a day). |
| D2 | Gemini capacity | **DECIDED (owner, 2026-11-23 night): the second judge is `glm-5.3-flash` through SumoPod ($0.015 / M in, $0.25 / M out), OPS-54 #512; one test call matched the owner's label, ~$0.00007 a call.** Earlier proposal, superseded: Call the second judge through SumoPod, which lists `gemini/gemini-3.5-flash`, `gemini/gemini-3.7-flash`, `gpt-5-mini`, `qwen3.8-flash` and others on the same key and balance. Pick a Gemini model to keep ADR-035's families (DeepSeek + Gemini). Before the switch: one test call to confirm it answers JSON, and read SumoPod's price for it. Restart the rail calibration on the new judge (the 23 answers cached from gemini-2.5-flash are discarded: a judge is frozen before it is calibrated). | Paying Google was only about throughput (free tier 20/day), never quality. SumoPod removes the cap with no second bill. Cost: a few dollars from the ~$100 balance (price to be confirmed). Free fallback: batch ~20 items per Gemini free-tier call (about 400 items a day), calibrated in that same batched form. |
| D3 | SYS-225 `--prune` on production | **Approve with conditions:** verified pg_dump first; a `--dry-run` that lists the merges to undo; the run only if the merge task is calibrated under D5; then AC5 completeness re-measured. | Each undo is exact and reversible. A wrong merge (Prabowo ~ Listyo) costs a reader more than a missed merge. Risk: the strict panel will also undo some correct merges (on the rail it false-failed ~5 of 23). |
| D4 | Rail judge 0.52 | **Don't tune in OPS-53. Open a research entry first (ADR-035 rule 3).** Tune prompt/evidence on the 250 v1 delegate rows and the dev anchors, keep the 50 owner rows held out for calibration only. Rail v2 (SYS-234) proceeds; it is not re-measured now. P2. | Tuning on the 50 owner rows would leak the test set. No rail bar is scheduled; `ENTITY_RAIL=same_story` stays the fallback. |
| D5 (new) | Calibration gate weakness | **DECIDED (owner, 2026-11-23 night): OPS-55 #513, released.** calibration also needs Cohen's kappa ≥ 0.60 and ≥ 10 failing-label anchors. Merge anchors are the SYS-225 100 (3 wrong) plus SYS-226's 80 rated pairs (10 wrong): 180 rows, 13 negatives, all delegate (`delegate-anchored`). | Without it, the panel could pass merge calibration by saying "correct" every time, and then prune nothing. This changes ADR-035's rule, so it is the owner's call. |

## Order once the owner agrees
1. QA: OPS-53 and SYS-231. Dev: the rail calibration resumes 11-24/11-25 ($0).
2. Owner: D1 (SYS-135 AC4 text) and D5 (ADR-035 amendment, OPS-55).
3. OPS-54 #512 (GLM judge) and OPS-55 (D5) built. Merge calibration on the 180 anchors (~$0.02 with GLM).
4. If calibrated: SYS-225 merge task + per-merge undo, dry run, backup, `--prune` (D3). If not calibrated: the owner chooses to keep or undo batch 1 (it passed AC5; 97/100 by the delegate).

## Success criteria
- No ticket waits on owner labels or on a free-tier quota for more than 2 days.
- SYS-135 verified by ~2026-12-08. SYS-225's prune done or decided by ~2026-12-01.
- The panel never passes a calibration that a constant answer would also pass (D5 test).

## Not doing
- Re-judging closed tickets, or re-measuring rail v2 now.
- A third judge, fine-tuning a judge, or an owner-label UI (OPS-53 out of scope).
- Tuning any judge on the owner's 50 rail rows.

## Risks
- The merge panel may not calibrate either (the rail did not). Then SYS-225 AC4 cannot pass, and the owner decides batch 1's fate.
- The SumoPod judge spends from the shared ~$100 balance that also pays extraction, the newsletter and search; the run's $ cap (CALIBRATE_MAX_USD and a prune cap) bounds it.
- Delegate-only merge anchors inherit the delegate's leniency (rail: 0.14 vs the owner's 0.26). This is flagged on every line, and owner flags are added as anchors.

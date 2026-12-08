# ADR-035: Quality bars without owner hand checks

**Status:** accepted (owner, 2026-11-23) · **Deciders:** owner, CTO, PM · **Ticket:** OPS-53

## Context
- Since OPS-50 (2026-11-14), 7 of 38 tickets carried an `owner` AC, every one a labelling job of 50 to 1,250 rows
  (merge precision, rail noise, link precision, Terkait lines). Four were open on 2026-11-23 and held QA.
- Two features were built before their bar was measured and then failed at the hand check: SYS-226 (0.875 < 0.95)
  and SYS-228 v1 (69/250 > 50).
- A delegate rater drifts. G2: Claude agreed with the owner on 142/150 (kappa 0.89). Rail held-out spot check:
  40/50, with 9 of the 10 disagreements lenient; on that sample the owner's noise rate was 0.26, Claude's 0.14.
- The owner does not want to do hand checks (2026-11-23).

## Decision
1. **Factual bars are scripts.** When an AC defines "correct" by data (SYS-135: the member is in the group on the
   latest KSEI `as_of` and in that week's news), the check is a `live:` command, at $0.
2. **Semantic bars are judged by a frozen panel** (`scripts/judge_panel.py`, OPS-53): two model families,
   DeepSeek (`OPENAI_MODEL`) and Gemini (`GEMINI_MODEL`), one guide per task, spend logged `eval:<model>`.
   - Strict combination: a disagreement, an `unsure` or an unparseable answer gives the failing label.
   - Calibration: a task's verdicts count only when the panel agrees with that task's owner-labelled anchor rows
     on >= 0.90 of at least 30 rows; else `uncalibrated`. A task with delegate labels only says `delegate-anchored`
     on every line, so QA and the owner see it.
   - A bar passes at the conservative end: the one-sided 95% Wilson bound of the failure rate. At n = 100, 97
     correct does **not** pass a >= 0.95 precision bar (bound 0.073); 300 items with <= 8 errors do.
3. **Research before the build.** A ticket that sets a quality bar cites the EXPERIMENTS.md entry that measured it
   on development draws with the frozen method and panel; the build ticket re-checks fresh held-out draws only.
   (Rail v2 is the model: dev draws, method search, freeze, held-out.)
4. **The owner decides, never labels.** `owner` ACs stay for decisions (spend, retire a source, trade-offs). Any
   wrong item the owner happens to see is a flag, with no schedule; it is appended to that task's anchors.

## Alternatives rejected
- Full delegation to one rater with no anchor: measured lenient bias (0.14 vs 0.26).
- One owner calibration of ~50 rows per new judgement type: most faithful, still recurring hand work.

## Consequences
- Anchors available today: rail 50 (`reports/rail_eval/heldout/owner_spot_check.csv`), G2 links 150. Merges and
  tie-break pairs have no owner anchor: delegate-anchored until the owner flags rows.
- Conservative bounds need larger samples (~300 for a 0.95 precision bar); judge calls are cheap (~$0.0001 each).
- Not re-opened: closed results, and the rail v2 held-out 0.130, which the owner kept by reverting a34dabf.
- Literature: prediction-powered inference (arXiv 2406.04291, 2408.15204), Trust or Escalate (arXiv 2407.18370),
  self-preference bias (arXiv 2410.21819), MT-Bench (arXiv 2306.05685).

## Amendment (owner, 2026-11-23 evening)
- Where items can be fixed one by one, judge every item and undo the wrong ones instead of gating the whole set on a sample (SYS-225: a 300-sample gate failed 55% of the time at the measured 3% error and reverted all 261 groups).
- A factual check must be able to fail: it tests something the code does not compute from the same rule (SYS-135 AC4's name check).

## Review point
The first owner flag that contradicts a bar the panel passed, or the panel failing calibration on a task.

## Amendment (owner, 2026-11-23 night): the second family is GLM, through SumoPod
- The panel is DeepSeek (`deepseek-v4-flash`) + Zhipu GLM (`glm-5.3-flash`), both on the SumoPod key and balance, GLM at $0.015 / M input and $0.25 / M output. Gemini on Google's free tier (20 requests a day) is dropped from the panel. Ticket OPS-54 #512.
- Why: the free tier capped every bar at 20 items a day; SumoPod serves other families on the key we already pay (EXPERIMENTS.md 2026-11-23). ~990 calls cost ~$0.07.
- Risk accepted: DeepSeek and GLM are both Chinese open-weight families, so their errors may correlate more than DeepSeek's and Gemini's would. The calibration on owner anchors measures the pair as it is.

## Amendment (owner, 2026-11-23 night): calibration rejects a rubber stamp
- A task is calibrated only when the panel has agreement >= 0.90 on >= 30 anchors, **and Cohen's kappa >= 0.60, and it finds >= 3/4 of the failing-label anchors, of which there are >= 10.** Ticket OPS-55 #513.
- Why: on the 180 merge anchors (13 wrong), an always-correct judge agrees on 0.928. Kappa alone passes a panel that finds 7 of 13 wrong merges (kappa 0.68).
- Consequence: the rail (8 owner `noise` rows) stays uncalibrated until owner flags bring it to 10.

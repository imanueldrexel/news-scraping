# Entity timeline (Linimasa): CTO decisions (2026-11-24)

Upstream: `../product-manager/entity-timeline.md`. Design: `../architect/entity-timeline.md`, ADR-036 (proposed).
Research:
- `reports/Entity timeline event salience.md`, the academic literature;
- `reports/Entity timeline current practice.md`, practice from 2024-2026, which revises the first report.

## Build vs buy
**Build, in the existing stack.**
- No vendor serves Indonesian entity timelines over our own 30-portal archive.
- NewsCatcher and Perigon cluster their own feeds, per query.
- No open-source story clusterer is usable as-is. Priberam (2022) ships pre-extracted features only, there is no public Story Forest code, Kagi's repo is the front end only, and BERTopic models topics, not events.
- The venv already has the pieces: complete linkage, Hungarian matching, faiss and sentence-transformers. The only new dependency is `datasketch` (MIT, Python 3.9).

## Owner decisions (2026-11-24)
1. **Granularity:** one moment per real-world occurrence. The angles of one scandal on the same days form one moment.
2. **LLM budget:**
   - a separate `TIMELINE_DAILY_COST_LIMIT_USD = 0.50` (~$15/month), logged `timeline:<model>`;
   - plus a one-off **$10** for the existing ~3 months of history.

   Extraction keeps its own $1.50 cap, of which it already spends ~$1.45/day (`api_usage_log`, last 7 days: 31,375 calls, $10.15). Total project run-rate rises to ~$2/day.

3. **Moment formation (2026-11-24, owner, amending ADR-036):** hierarchical. The tree proposes parent merges nearest-first, and the judge approves each one. Parents are the moments and the atoms are their angles. A veto becomes a cannot-link. Parents taken by a distance cut alone are rejected (the SYS-67 inversion).

## Strategy
- **Order:** research R0-R5 now (offline, ~$3-5 of `eval:` spend). The build tickets follow only after SYS-133 #310 passes QA, and only once the gate run on fresh test entities passes.
- **The bet:** purity from construction, recall from the budget. Without the judge's budget the timeline is over-split, never mixed. This is the owner's tolerated failure, so the feature is safe to ship at any spend level.
- **Reversibility:** a two-way door. New tables, a nightly step and a page section. Nothing changes NEWS_L1/L2, extraction, the newsletter or Tanya Berita. Removal = drop the step and hide the section. The kill rule (unused 4 weeks) stays.

## Risks
- **Budget ceiling:** at $0.50/day, Prabowo-class pages may stay partly over-split. R4 measures the calls each tier needs; if the gap is large, it is the owner's call to raise the cap.
- **The SumoPod balance is shared.** A drained balance stops extraction, the newsletter, search and the timeline together. The timeline's cap keeps it from being the one that drains it.
- **Encoder download:** ~2.2 GB on the laptop, plus ~15 min a night on CPU and ~20 h once for history. This is only incurred if R2's test shows the instruct model wins.
- **Event lines in extraction:** an extraction-prompt change if R4 proves it pays. That would be its own ticket and its own cost line, not bundled.

## Review point
After R5's gate run on fresh entities. Then again 4 weeks after go-live, under the kill rule.

## 2026-11-29: after SYS-249 (owner chose round 2)
- **QA SYS-249 now.** It is research: its ACs ask for a valid measurement, which the complete run gives. QA re-runs on caches at ~$0 new spend.
- **Round 2 (SYS-252 #537), not a pause.** The owner's 11-23 rule (a required feature goes on, bars stay) applies. Levers are spec compliance (central-only, SYS-250 #535) and a deterministic shared-anchor merge rule. Using a panel model as a merge judge was rejected: the same models grade purity.
- **Spend:** SYS-249 used $2.58 of its $3.00; SYS-252 gets its own <= $3.00 `eval:` cap. Production cap unchanged ($0.50/day; projected $0.30/day at SYS-249's winner).
- **Review point:** SYS-252's AC4. If round 2 also fails with central-only membership, reconsider the moment definition with the owner before a round 3.

## 2026-11-29 (later): SYS-252 AC4 recommendation (proposed, awaiting owner)
- **Verdict: iterate, no held-out run.** LB 0.805 vs 0.90. A held-out run at ~87/100 spends the fresh entities on a known fail.
- **Lever: rubric parity, not a definition change.** The merge prompt (`card_pair_prompt`) lacks the strict `different` rules that the panel grades purity with (`moment_guide.md`, also in `event_pair_guide.md`). This is a prompt-and-protocol fix with no new model and no new dependency. The production cost stays within the cap: arm B at most doubles the merge calls, so the projection is ~$0.12-0.32/day against $0.50.
- **Independence caveat:** the merge judge and one panel judge are the same model (frozen since R4). Parity with the owner's definition is legitimate, but the independent evidence is glm-5.3-flash's verdict and the held-out gate on fresh entities. A dev pass with the glm-only splits still open is a reason for caution before the held-out run.
- **Review point unchanged:** if round 3 fails, the moment unit goes back to the owner before any round 4.
- **Owner chose option A (2026-11-29).** SYS-254 #541 filed and released. The independence caveat above goes into its AC5 reading.

## 2026-11-29 (night): after SYS-254, the moment unit changes (owner: frame unit + E1/E2)
- **Verdict:** stop iterating merge rules and prompts (three rounds, 79 -> 87). Change what a moment is.
- **The new unit:**
  - the core moment is one actor's one act on one stated date;
  - code decides it over per-article LLM event frames, and the judge only adds recall inside a frame-compatible group;
  - this is the literature's pattern: Min et al. 2024 cut same-type false merges by 31-90% with argument elaboration, and Story Forest gets 0.96 by narrowing the unit.
- **Reversibility:** a two-way door; research-only until E1/E2 report.
- **Spend:**
  - E1 and E2 are capped at $1 each (`eval:`);
  - production frames would ride the extraction call as a separate cost line, decided in the build lane;
  - TIMELINE's $0.50 cap is unchanged.
- **Measurement integrity:**
  - E2 measures the panel's real false-fail rate before any new gate run;
  - any pass is confirmed on a fresh draw, because the R0 draw has been tuned against for four rounds;
  - builder/grader overlap stays a caveat (the frame extractor and deepseek are panel models); a third-family shadow judge gets its own ticket once priced.
- **Review point:** E1's KEEP/KILL. KILL sends the unit to the owner again; the fallback is floor v0 (headline timeline, syndication-only).

## 2026-11-29 (late night): after SYS-255, option B (owner)
- **Verdict:** E1 killed the v1 frame rule, not the frame idea. Do not tune on the 100 dev-A moments; they have been scored against five times.
- **B in one line:** floor first, one bounded redesign on a fresh draw, then stop. A two-way door; no schema, no production change.
- **Spend:** SYS-256 <= $0.25, SYS-258 <= $1.50, OPS-63 <= $1.00, SYS-257 $0. Total <= $2.75 of `eval:` money; TIMELINE's $0.50/day production cap is untouched.
- **Honesty about the design:** SYS-258's bars are proposals. Two arms on one sample carry about 10% family-wise false-pass risk; a pass only unlocks the arm-build ticket, and the held-out gate run still decides.
- **Review points:** SYS-256's PASS/FAIL (does the floor ship as the interim page?), then SYS-258's KEEP/KILL. KILL goes to the owner with two choices: floor alone, or the story unit.

## 2026-11-30 (night): ruling on judge independence for the ADR-036 build (cc PM)
**Question:** the merge judge (`deepseek-v4-flash`) is also one of the two panel judges that grade purity, so can the 87% be inflated by the same model grading its own merges?

**Measured, not argued** (the panel's cached per-judge replies, `reports/judge_panel/moment_cache.jsonl`, the same moments the gates used):
| Draw (SYS-254 arm) | deepseek pure | glm pure (the judge that did not merge) | strict AND | both mixed / split / agree |
|---|---|---|---|---|
| dev A, 100 moments | 88 (LB 0.816) | 91 (LB 0.852) | 87 (LB 0.805) | 8 / 5 / 95 |
| dev B, 200 moments (fresh draw) | 180 (LB 0.860) | 178 (LB 0.848) | 175 (LB 0.831) | 17 / 8 / 192 |

The independent judge is as lenient as the shared one (3 more pure on dev A, 2 fewer on dev B) and agrees with it on 95-96% of moments. If the shared model were flattering its own merges, glm would grade lower. It does not.

**Ruling: no third-family judge now; the build proceeds.**
- The strict AND is the conservative reading: it counts a split verdict as mixed, which is why the strict LB sits 0.02-0.03 below either judge alone.
- Keep the merge judge on deepseek: its measured recall (0.993-1.000) and hard-negative mixing (0.000) came from this model, and a swap would reopen R4 for no measured gain.
- T5's monitor reports, every week, each judge's pure rate beside the strict AND. If the two rates differ by more than 0.05 on two consecutive weekly samples, or the panel's anchor calibration (OPS-54's kappa floor) is lost, buy a third-family shadow judge as its own priced ticket. Until then it is a line in the report, not a gate and not a new knob.
- Residual risk, said plainly: deepseek and glm are different vendors' models but both are general instruction models behind one gateway, so a blind spot they share (calling a follow-up "the same occurrence") would pass both. The 13% is mostly that kind of case; the page shows the angles for that reason.

**Spend check before T5.** The history run (up to $10) plus about $0.16/day of judge spend (about $5 a month) plus labels are inside the owner's separate `TIMELINE_DAILY_COST_LIMIT_USD = 0.50` and the one-off $10, but all of it draws on the one SumoPod balance that extraction (about $36 a month) also uses, and that balance ran dry once (OPS-45). **Condition:** T5's history run starts only after the balance is read and shown to cover the run plus a month of extraction. I have not seen today's balance; the owner holds it.

**Reversibility:** two-way door. Nothing here touches extraction, the newsletter or the FAISS stores; the `TIMELINE_ENABLED` switch and the weekly monitor are the rollback.

## 2026-11-30 (afternoon): run the SYS-259 timeline build once before its first night? Yes (owner aligned)

**Decision:** one manual production run of `scripts/build_timeline.py` at 13:37 WIB, right after the owner-approved backup + migration.
**Why:** SYS-259 AC4 needs 3 *consecutive* nights. A failure tonight would cost a day of the lane and wait for the owner, who is away from the laptop. A daytime run costs $0 (no model) and about a minute, had headroom (12.4 GB free, no crawl until 19:00), and is idempotent (tonight's run updates the same rows).
**Alternatives:** wait for 21:00 (no early signal), or a test-DB rehearsal (already done by the integration suite; it says nothing about production scale).
**Result:** exit 0 in 45 s; 3,150 articles -> 3,098 groups -> 1,995 atoms/events; 0 `timeline:` usage rows (EXPERIMENTS.md 2026-11-30 smoke run).
**Trade-offs accepted:** production now holds timeline rows before the first night; one daytime `crawl_log` row (8618) that QA must not count (noted in `tickets/SYS-259.md`).
**Residual risk for tonight:** 0 articles were embedded (the day files already existed), so tonight is the first production-scale *encode*; peak memory was not measured. It runs after extraction (74-350 min recently), well inside the task's 8 h limit.
**Review point:** the first `task='timeline'` row after 21:00 tonight; if it fails, its `error_msg` decides the fix before SYS-260 builds further.


## 2026-12-01 (night): SYS-269 AC1/AC2 become reported, not gated (owner aligned, option B)

**Context:** QA round 1 BLOCKED SYS-269 #561 on two findings. B1 #563 (AC1): 621 of 636 quotes verbatim (0.976) on the dev's run and 621 of 634 (0.979) on QA's re-run, against a bar of 0.98, which is 1 to 3 quotes. B2 #564: Verify crashes, because two concurrent `--dev-b` runs tore the cache and ledger files. AC2 sits on its bar: 183/200 (LB 0.877) on one extraction and 187/200 (LB 0.9001) on the other. The owner had already said go on AC4.
**Decision:** AC1 and AC2 are changed (owner, 2026-12-01) so that the verbatim share and the `real` LB are printed and reported, not gated. Parse >= 0.99, <= $0.30 a day and <= $1.00 total spend stay gated. Quote protection moves to SYS-270 #562, whose AC1 already drops a mention whose quote is not verbatim (100% by construction, ~2.4% of mentions lost). Mention truthfulness is tested end to end by SYS-270's pooled moment purity line and its owner AC5.
**Why:** SYS-269 is a research gate whose output is the owner's go, which is already given. At n ~ 635 the 95% interval on verbatim is about ±1.2 points, so 0.976-0.979 cannot be told from 0.98, and the misses are a corrected typo, a "..." join or a headline used as the quote, not invented quotes. AC2 flips with the extraction. A re-measure would spend money to confirm a decision already made.
**Alternatives rejected:**
- A. Lower AC1 to 0.97 only: AC2 still fails in the committed report, and the bar would be fitted to the result.
- C. Keep the bars, add the drop and re-measure on a fresh draw: ~$0.12 plus a new draw and ticket, and AC2 stays a coin flip.
**Trade-offs accepted:** no standalone proof that mentions are truthful at LB >= 0.90. If SYS-270's purity line comes back NOT SUPPORTED, extractor truthfulness is the first suspect; re-measure it then on a fresh draw (not dev A or dev B).
**Still required for PASS:** dev fixes #564 so that Verify runs, and makes Verify's exit follow the changed ACs (no gate on verbatim or LB). QA's round 2 judges B1 against the changed AC1.
**Reversibility:** two-way door. Research only, no production code.

## 2026-12-04: SYS-263 AC4 spend-check addendum (owner)
- **Live baseline vs Nov 30 estimate:** `KNOWLEDGE_LLM_MODEL` switched to `glm-5.3-flash` on 2026-11-28 (`$5.14` over 68,519 calls, `~$0.075/1k` articles), lowering steady-state extraction from DeepSeek's `~$36/mo` to `~$7.50–$8/mo` at ~3,285 new articles/day (`~$13/mo` combined with the `~$5/mo` timeline pair judge).
- **Owner ruling:** Owner read a `$15.30` SumoPod balance on 2026-12-04, accepted it as covering the `$10.00` history run plus ~12 days of ongoing production runway at the `~$13/mo` GLM+judge rate, amended AC4 accordingly, and authorized running `SYS-263` AC2 (`scripts/build_timeline.py --history --budget 10`).

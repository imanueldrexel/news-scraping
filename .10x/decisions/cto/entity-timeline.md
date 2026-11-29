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

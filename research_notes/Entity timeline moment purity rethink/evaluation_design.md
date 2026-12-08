# Evaluation design for the LLM-judged moment-purity gate (judge reliability, noise floor, aggregation, sample size, bounds)

Scope: is "two LLM judges, strict AND, purity Wilson one-sided 95% lower bound >= 0.90 on n=100 non-singleton moments" a sound and attainable measurement; how much of the 13/100 failures could be judge noise; which designs keep the bar's meaning (true purity >= 0.90 with confidence) while removing measurement artefacts.

All numbers marked **[computed]** were computed for these notes with scipy 1.x in the project venv (scripts reproduced at the end of the last section). In-house facts cite repo files (paths relative to the repo root).

**Headline facts the report writer must not miss:**
1. **The "96 of 100" wording is wrong for the code as written.** `newscrawler/core/judge_panel.py` uses `Z_ONE_SIDED_95 = 1.645`. With that z, **95/100 passes (LB 0.9008)** and 94/100 fails (LB 0.8882). 96/100 is the cut only under z = 1.96 (a two-sided 95% / one-sided 97.5% Wilson) or under a one-sided 95% Clopper-Pearson bound [computed]. `tests/unit/test_sys241_acceptance.py` asserts only that 96 passes and 90 fails, so it doesn't pin 95 either way. The brief's "needs 96%" is really "needs 95%" under the frozen code.
2. **Judge noise can't explain the gap.** Of the 13 failures, at most the 5 splits are plausibly noise. Even crediting all 5 gives 92/100, LB 0.864, which still fails at n=100 [computed]. The 8 failures where both judges said mixed, and the content of all 13 failures (a different date, number, decision or speaker), are mixed by the rubric's own definition (`EXPERIMENTS.md`, 2026-11-29 SYS-254 entry).
3. **n=100 forces the method to be about 96% pure to pass reliably.** True purity of 0.9607 gives an 80% chance of passing at n=100. At n=400 the figure is 0.934, at n=600 it is 0.930 [computed]. Raising n keeps the bar (LB >= 0.90 at one-sided 95%) and removes most of this artefact, but it changes the pre-registered protocol.
4. **The calibration anchors are much easier than real moments.** Inter-judge kappa is 0.95-1.0 on anchors but only about 0.42-0.74 on real moments [computed from the split counts]. So the panel's false-fail rate on real, multi-angle pure moments is unmeasured.

---

## 1. LLM-as-judge reliability (2023-2026): agreement with humans, inter-LLM agreement, biases, strictness, same-event judgments

### Takeaway
Strong LLM judges reach roughly human-human agreement on simple binary correctness and preference tasks (about 80% on MT-Bench; PoLL kappa 0.76-0.91). They show leniency, prompt and length sensitivity, self-preference, poor run-to-run self-consistency, and overconfident forced decisions on "same event" judgments. Agreement measured on easy, balanced anchors overstates agreement on skewed real data. The literature on LLM judges for event-cluster purity is thin: the closest work is LLM-vs-human cross-document event coreference, and LLM topic and cluster coherence ratings.

### Cited Findings
- GPT-4 as judge matches controlled and crowdsourced human preferences at over 80% agreement, the same level as human-human agreement. The paper names position, verbosity and self-enhancement biases plus limited reasoning, and says some are minor or mitigable. — [Zheng et al. 2023, Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena](https://arxiv.org/abs/2306.05685)
- Across 13 judge models on a high-human-agreement QA setup (TriviaQA), only the best and largest models aligned reasonably, and their scores still differed from human scores by up to 5 points. Judges were sensitive to prompt complexity and length and **tended toward leniency**. High percent agreement can hide very different scores, so the authors recommend chance-corrected metrics (Scott's pi). — [Thakur et al., Judging the Judges, GEM 2025](https://aclanthology.org/2025.gem-1.33); [arXiv 2406.12624](https://arxiv.org/abs/2406.12624v6)
- PoLL used a panel of 3 judges from 3 disjoint families (Command R, Haiku, GPT-3.5), with max (majority) voting for binary QA judgments and average pooling for 1-5 scores. Cohen's kappa against humans: PoLL 0.763 / 0.906 / 0.867 vs GPT-4 0.627 / 0.841 / 0.830 on NQ / TriviaQA / HotpotQA. GPT-4 "over-reasons"; a "don't overthink" prompt raised its NQ kappa to 0.725. The panel had the smallest spread of accuracy deltas against humans (SD 2.2 vs 6.1 for GPT-3.5) and was 7-8x cheaper. — [Verga et al. 2024, Replacing Judges with Juries (PoLL)](https://arxiv.org/html/2404.18796v2)
- LLM evaluators recognise their own generations above chance and prefer them. Self-preference strength correlates linearly with self-recognition ability (shown by fine-tuning). — [Panickssery, Bowman, Feng, NeurIPS 2024](https://arxiv.org/abs/2404.13076v1)
- Harmful self-preference (favouring an objectively wrong self-generated answer) persists where the model is a weak generator. Long chain-of-thought before the verdict mitigates it. — [Do LLM Evaluators Prefer Themselves (arXiv 2504.03846)](https://arxiv.org/html/2504.03846v3)
- LLM judges have low intra-rater reliability across runs. Forcing determinism (sampling off) lowers agreement with humans. The paper argues for Krippendorff's alpha as a chance-corrected agreement measure. — [Rating Roulette, arXiv 2510.27106](https://arxiv.org/html/2510.27106) (snippet-level; not read in full)
- Agreement metrics such as Krippendorff's alpha can mislead under the skewed label distributions typical of AI evaluations. — [arXiv 2509.12382](https://arxiv.org/pdf/2509.12382v1) (snippet-level)
- **Same-event judgments:** on cross-document event coreference framed as pairwise classification, zero-shot GPT-4 beat crowd workers "by a large margin" and was comparable to trained annotators. It was overconfident and "forces annotation decisions even when such decisions are not warranted due to insufficient information". No numeric accuracies are on the landing page. — [Zhao, Xue, Min, CoNLL 2023](https://aclanthology.org/2023.conll-1.38)
- On the ECB+ event-coreference benchmark, GPT-4 reached about 70 CoNLL F1 (Claude-2 56.9) against 85.7 for a specialised pipeline. — [arXiv 2404.01921](https://arxiv.org/pdf/2404.01921) (snippet-level)
- Topic and cluster coherence: LLM ratings of top-word coherence correlate with humans better than NPMI/C_v, approaching the inter-annotator ceiling. G-Eval cluster-cohesion prompts reached Pearson r 0.68 with human labels. ProxAnn finds the best LLM proxy annotators statistically indistinguishable from a human annotator, and warns that Kendall tau 0.48-0.58 is hard to read on its own. — [ProxAnn, arXiv 2507.00828](https://arxiv.org/pdf/2507.00828); [arXiv 2510.04226](https://arxiv.org/pdf/2510.04226) (snippet-level)
- Trust-or-Escalate: judge only when estimated confidence is high, escalate to a stronger judge otherwise. Fixed-sequence testing on a small *human-labelled* calibration set gives a provable guarantee of human agreement >= 1 - alpha. It reports over 80% guaranteed agreement at about 80% coverage where GPT-4 alone rarely reaches 80%. — [Jung, Brahman, Choi, ICLR 2025](https://arxiv.org/abs/2407.18370)
- **In-house:** the panel calibration on the frozen anchors was splices flagged 40/40 mixed, near-copies flagged 0/40 mixed, kappa 1.000. Latest round: 87/100 pure; of 13 failures, both judges said mixed on 8 and split on 5. Failures by origin: 9 multi-atom merges, 4 single atoms. — `EXPERIMENTS.md` (2026-11-29 SYS-254 entry)
- **In-house:** the merge (pair) judge is `deepseek-v4-flash`, which is also one of the two panel judges. The labels are written by `glm-5.3-flash`, the other panel judge. — `EXPERIMENTS.md` (2026-11-29 SYS-254 entry, Method)

### Inferences
- **The anchors don't represent real difficulty.** The panel's agreement on real moments is far below its agreement on anchors [computed, Cohen's kappa from the 2x2 implied by the split counts]:
  - Latest round (87 both pure, 8 both mixed, 5 split): observed agreement 0.95, **kappa about 0.73-0.74** whichever judge the splits fall to.
  - Previous round (87 both pure, 4 both mixed, 9 split): observed agreement 0.91, **kappa about 0.42-0.44**.
  - Anchors: kappa 0.95-1.0. Part of the drop is the kappa prevalence paradox (87% pure), but most of it reflects the grey zone. Spliced two-event moments and verbatim near-copies are the easy extremes. Real pure moments (multiple angles and outlets, reactions on the same days) are the hard case, and nothing measures them.
- **Self-preference cuts the other way here.** Panickssery-style self-preference concerns a judge grading text it generated. Here the judged objects are clusters of human-written articles, so self-recognition doesn't apply directly. But `deepseek-v4-flash` decided the merges *and* grades them, so its blind spots on "same occurrence" are shared between builder and grader. That is a correlated error, and it biases measured purity **upward** (optimistic), not downward. Strict AND partly protects against it, because glm must also say pure. Diagnostic: tabulate which judge is the "pure" voter in each split. If deepseek is disproportionately the lenient voter on deepseek-merged moments, report it.
- **Leniency in the literature does not mean this gate is lenient.** The literature's leniency findings concern scores for answers. The rubric here is strict ("same topic, different decision/statement/number/date = mixed"), and the observed failures are rubric-true. The evidence points to the panel applying the strict rubric faithfully, not to harsh noise.
- **Zhao et al.'s "forced decisions under insufficient information" is a likely mechanism for the splits.** A judge that cannot tell whether two cards describe one occurrence must still answer pure or mixed. Asking for an evidence-backed verdict addresses this without moving the bar (section 5).

### Gaps
- No found study measures LLM-judge accuracy specifically for **news event-cluster purity** or for **Indonesian**-language same-event judgments. The CDEC work is English pairwise. No numbers exist for deepseek-v4-flash or glm-5.3-flash as judges.
- No published false-fail (or false-pass) rates for LLM judges on multi-angle same-event clusters were found. That number has to be measured in-house (section 5).
- Rating Roulette, the Krippendorff-skew paper, ProxAnn and the ECB+ numbers were seen only as search snippets; check the full texts before quoting exact figures.

---

## 2. Aggregation: strict AND vs majority-of-3 vs unanimous vs adjudicator; error compounding; estimating judge error without hand labels

### Takeaway
Strict AND (a split counts as a fail) roughly doubles the per-judge false-fail rate on truly pure moments and multiplies the panel's sensitivity, Se_panel = Se_A * Se_B. That makes the observed pure rate a *conservative* (downward-biased) estimate of true purity. The statistically clean fix is to keep the target (true purity LB >= 0.90) and either (a) correct for measured judge error or (b) use a better-calibrated aggregate (majority of 3 diverse judges, or a third-judge adjudicator on splits). Both change the protocol. With only two judges and one population, judge error can't be estimated from the real data alone: a two-rater latent-class model is not identified. Constructed anchors, or the Hui-Walter design with the pre-registered prominence strata as populations, are the label-free routes.

### Cited Findings
- PoLL uses max (majority) voting across 3 judges from different families for binary judgments and reports higher human agreement than a single strong judge. — [Verga et al. 2024](https://arxiv.org/html/2404.18796v2)
- Trust-or-Escalate escalates uncertain cases to a stronger judge (a cascade), but its guarantee needs a small human-labelled calibration set. — [Jung et al., ICLR 2025](https://arxiv.org/abs/2407.18370)
- Rogan-Gladen estimator: true prevalence = (apparent prevalence + Sp - 1) / (Se + Sp - 1). Var = AP(1 - AP) / [N (Se + Sp - 1)^2], where the denominator term is Youden's index. Estimates can fall outside [0, 1]: below 0 when AP < 1 - Sp, above 1 when AP > Se. Adjusted CIs (Lang-Reiczigel) exist. — [Speybroeck et al., summarised via epiR / PMC7358696](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7358696/); [epiR epi.prev documentation](https://search.r-project.org/CRAN/refmans/epiR/html/epi.prev.html)
- Hui-Walter (1980): two or more tests can be evaluated without a gold standard by applying them in **two or more subpopulations with different prevalences**, under conditional independence given true status. Two tests in a single population are **not identifiable**. Latent-class models are sensitive to misspecification, and conditional dependence needs explicit handling. — [PMC4493568](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC4493568/); [PMC4199084](https://pmc.ncbi.nlm.nih.gov/articles/PMC4199084); [PMC6884669](https://pmc.ncbi.nlm.nih.gov/articles/PMC6884669)
- **In-house:** the panel's combine/calibrate code computes agreement and Cohen's kappa against anchor rows (owner, else constructed), with thresholds MIN_AGREEMENT 0.90, MIN_KAPPA 0.60, MIN_FAILING_ANCHORS 10, MIN_FAILING_RECALL 0.75. — `newscrawler/core/judge_panel.py` lines 26-28, `calibrate()`

### Inferences (formulas and worked numbers)
**Error model.** Let p be true purity. For each judge j, Se_j = P(says pure | truly pure) = 1 - f_j and Sp_j = P(says mixed | truly mixed) = 1 - b_j. Assuming conditional independence:
- Strict AND (pure only if both say pure): Se_AND = (1-f_A)(1-f_B), so the panel false-fail rate is 1 - (1-f)^2 ≈ 2f. Sp_AND = 1 - b_A b_B.
- Adjudicated or "either says pure" (OR): false fail f_A f_B ≈ f^2, but false pass ≈ 2b. **OR weakens the bar's meaning and should not be used.**
- Majority of 3: false fail = 3f^2(1-f) + f^3, and false pass the same function of b.

| per-judge f | AND false-fail | OR false-fail | majority-of-3 false-fail |
|---|---|---|---|
| 0.01 | 0.0199 | 0.0001 | 0.0003 |
| 0.02 | 0.0396 | 0.0004 | 0.0012 |
| 0.03 | 0.0591 | 0.0009 | 0.0027 |
| 0.05 | 0.0975 | 0.0025 | 0.0073 |
| 0.08 | 0.1536 | 0.0064 | 0.0182 |
[computed]

Observed pure rate: E[obs] = p * Se_panel + (1 - p)(1 - Sp_panel).

**How much of the 13 failures could be noise.**
- If all 5 latest-round splits were false fails on truly pure moments (~92 of them), then f ≈ 5 / (2 * 92) ≈ 0.027 per judge. Under independence the expected number of pure moments **both** judges wrongly fail is 92 * f^2 ≈ **0.07**. So the 8 concordant failures are almost surely not independent noise [computed].
- For the previous round (9 splits): f ≈ 0.047, expected both-wrong ≈ 0.21 [computed].
- The concordant failures could only be "noise" through *correlated* error, meaning a shared reading of the rubric. Their content (different date, suspect initials, payout ratio, interim vs final dividend, different speaker) is exactly the rubric's "different decision/statement/number/date". So they are rubric-true, and the noise ceiling is about 5 of 13.
- **Best case for noise:** 87 + 5 = 92/100, Wilson LB 0.8635 → still FAIL at n=100 [computed].

**Rogan-Gladen on 87/100 (point estimates)** [computed]:

| Se_panel | Sp=1.00 | Sp=0.95 | Sp=0.90 |
|---|---|---|---|
| 1.00 | 0.870 | 0.863 | 0.856 |
| 0.97 | 0.897 | 0.891 | 0.885 |
| 0.95 | 0.916 | 0.911 | 0.906 |
| 0.92 | 0.946 | 0.943 | 0.939 |
| 0.90 | 0.967 | 0.965 | 0.963 |

- For true purity to be >= 0.90 given 87% observed (Sp=1), Se_panel <= 0.967 is needed. That means a panel false-fail rate of >= 3.3%, i.e. per-judge f >= ~1.7% under AND.
- **But the bar is on a lower bound, not a point estimate.** The conservative corrected LB (Sp=1) is LB_obs / Se_panel. For 87/100 and Se=0.95 that is 0.805 / 0.95 = **0.847 → still FAIL** [computed].
- To be conservative, Se must enter as its *upper* bound (a lower bound on the false-fail rate). With near-copy anchors at 0-2/40 false fails, the lower bound on f is about 0, so the conservative correction is about zero. **The correction only helps once the panel is shown to false-fail realistic pure anchors at a measurable rate.** For example, 8/200 false fails gives a Wilson one-sided lower bound on f of ~0.023 [computed by hand from the Wilson formula].

**Observed count needed for corrected LB >= 0.90, if Se_panel were known (Sp=1)** [computed]:

| Se_panel | n=100 | n=200 | n=300 | n=400 | n=600 |
|---|---|---|---|---|---|
| 1.00 (= today's rule) | 95 | 187 | 279 | 370 | 553 |
| 0.97 | 93 | 183 | 272 | 361 | 538 |
| 0.95 | 92 | 180 | 267 | 354 | 528 |
| 0.93 | 90 | 176 | 262 | 347 | 518 |

**Label-free ways to estimate f and b:**
1. **Constructed anchors:** the existing ones (splices, near-copies) plus the new realistic ones in section 5. This is the only route that doesn't rely on modelling assumptions.
2. **Hui-Walter using the pre-registered prominence tiers (top/mid) as populations.** Two judges in two populations give 6 cell degrees of freedom for 6 parameters (2 prevalences, 2 Se, 2 Sp), so the model is just identified. But it assumes (i) conditional independence between the two LLMs, which is doubtful given a shared rubric and possibly shared training data, and (ii) the same Se/Sp in both tiers. It also needs the tiers' purity to differ (observed: 9 top vs 4 mid failures). Use it as a diagnostic only.
3. **Dawid-Skene with a third judge from another family.** Three raters in one population give 7 degrees of freedom for 7 parameters (just identified under conditional independence). As with Hui-Walter, correlated LLM errors bias it. No source on Dawid-Skene itself was retrieved; the identifiability counting above is standard latent-class reasoning.
4. **Test-retest.** Re-run the panel on the same 100 moments with different seeds or temperature. The flip rate per judge gives a lower bound on its random-error component (Rating Roulette shows this is non-trivial).

### Gaps
- No found source gives LLM-judge error rates under AND vs majority aggregation for binary "same event" decisions. The compounding formulas above assume conditional independence, which is probably violated in the direction that makes concordant errors more likely than f^2.
- The Dawid-Skene (1979) primary source was not retrieved in this session.
- The Lang-Reiczigel adjusted CI for Rogan-Gladen was named but not retrieved. If the gate moves to a corrected estimate, a bootstrap over both the anchor set and the sample is a defensible alternative.

---

## 3. Sample size: Wilson lower-bound arithmetic, power, legitimacy of larger n, sequential testing

### Takeaway
The pass cut falls from 95% observed at n=100 to 92.2% at n=600 (z = 1.645). The true purity needed for an 80% pass chance falls from 0.961 to 0.930. The type-I error at true p = 0.90 stays about 0.04-0.06 at every n. So **increasing n keeps the bar's meaning (one-sided 95% confidence that purity >= 0.90) and removes most of the "needs ~96%" artefact.** It is a legitimate protocol change, but it needs the owner's decision because n=100 is pre-registered. Wilson is slightly anti-conservative at some n (exact false-pass 0.0576 at n=100). Clopper-Pearson guarantees <= 0.05 and, at n=100, requires 96.

### Cited Findings
- The Wilson (score) interval was introduced by Wilson (1927). Brown, Cai and DasGupta recommend Wilson or Jeffreys for small n (n <= 40) and Agresti-Coull for larger n, where the three are very similar. Wald intervals are unreliable. — [Brown, Cai, DasGupta 2001, Statistical Science](https://projecteuclid.org/euclid.ss/1009213286)
- Wilson coverage oscillates around the nominal level, over-covering for some p and under-covering for others. Agresti-Coull is more nearly conservative and the longest. — [Brown, Cai, DasGupta 2002, Annals of Statistics](https://projecteuclid.org/journals/annals-of-statistics/volume-30/issue-1/Confidence-Intervals-for-a-binomial-proportion-and-asymptotic-expansions/10.1214/aos/1015362189.short)
- **In-house:** `wilson_upper(k, n, z=1.645)` gives centre = p + z^2/(2n), spread = z * sqrt(p(1-p)/n + z^2/(4n^2)), UB = (centre + spread)/(1 + z^2/n). The purity LB is 1 - wilson_upper(n - ok, n). — `newscrawler/core/judge_panel.py` line 218; `scripts/experiments/timeline_r5_gates.py` line 47
- **In-house:** previous purity results were 79/100 (LB 0.716) for SYS-249, 87/100 (LB 0.805) for SYS-252, and 83 and 87/100 for the SYS-254 arms. — `tickets/SYS-249.md`, `tickets/SYS-252.md`, `EXPERIMENTS.md`

### Inferences (worked numbers) [computed]
Formula (one-sided lower bound, z = 1.645 for 95% one-sided):

  LB(k, n) = [ p̂ + z²/(2n) − z·sqrt( p̂(1−p̂)/n + z²/(4n²) ) ] / (1 + z²/n),  with p̂ = k/n

Worked check, n=100, k=95: p̂=0.95, z²=2.706. Centre = 0.95 + 0.01353 = 0.96353. Spread = 1.645 × sqrt(0.000475 + 0.0000677) = 1.645 × 0.02330 = 0.03832. LB = (0.96353 − 0.03832) / 1.02706 = **0.9008 ≥ 0.90 → PASS**. For k=94, LB = 0.8882 → FAIL.

**Pass cut and power, bar LB >= 0.90:**

| n | k_min (Wilson z=1.645) | k/n | LB at k_min | k_min (Wilson z=1.96) | k_min (Clopper-Pearson one-sided 95%) | P(pass \| p=0.90) | P(pass \| 0.92) | P(pass \| 0.93) | P(pass \| 0.95) | p for 80% pass | p for 90% pass |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 100 | 95 | 0.950 | 0.9008 | 96 | 96 | 0.058 | 0.180 | 0.291 | 0.616 | 0.961 | 0.968 |
| 150 | 142 | 0.947 | 0.9078 | 143 | 142 | 0.031 | 0.144 | 0.270 | 0.664 | 0.957 | 0.964 |
| 200 | 187 | 0.935 | 0.9001 | 189 | 188 | 0.057 | 0.264 | 0.461 | 0.870 | 0.946 | 0.952 |
| 300 | 279 | 0.930 | 0.9017 | 281 | 279 | 0.046 | 0.305 | 0.558 | 0.951 | 0.940 | 0.945 |
| 400 | 370 | 0.925 | 0.9004 | 372 | 371 | 0.052 | 0.400 | 0.695 | 0.989 | 0.934 | 0.939 |
| 600 | 553 | 0.922 | 0.9017 | 555 | 553 | 0.041 | 0.478 | 0.812 | 0.999 | 0.930 | 0.934 |
| 1000 | 916 | 0.916 | 0.9004 | 919 | 916 | 0.049 | 0.704 | 0.961 | 1.000 | 0.923 | 0.926 |

LB at the observed counts (n=100): 79 → 0.716, 83 → 0.760, 85 → 0.782, 87 → 0.805, 88 → 0.816, 90 → 0.840, 92 → 0.864, 95 → 0.901, 96 → 0.914.

- **Interpretation.** The bar's *meaning* is "the procedure would pass a method with true purity 0.90 at most ~5% of the time". That is the P(pass | p=0.90) column, and it stays 0.04-0.06 at every n. What shrinks with n is the margin the method needs above 0.90. The artefact is the margin (n=100 needs ~0.96 true purity for 80% power), not the bar. **Increasing n is therefore a legitimate way to keep the bar.**
- **Even a big n doesn't rescue the current method.** At an observed 87%, n=600 gives LB of about 0.85. With the most generous noise reading (true purity ~0.92), the pass chance is 18% at n=100 and 48% at n=600 [computed]. Larger n fixes the instrument; it doesn't fix the method.
- **Combining judge noise with n** (Sp=1, P(pass)) [computed]:
  - p = 0.95, Se 1.00: n=100 0.616 / n=300 0.951
  - p = 0.95, Se 0.95: n=100 0.067 / n=300 0.061
  - p = 0.97, Se 0.97: n=100 0.456 / n=300 0.824
  - Under strict AND, a panel false-fail rate of 5% makes even a 95%-pure method fail almost surely, at any n. Without a correction, a larger n *amplifies* a biased instrument. So larger n and false-fail measurement or correction belong together.
- **Reusing the dev draw.** The same R0 dev draw (seed 20261124) has been re-scored across SYS-241/249/252/254 rounds and arms. Each look at p ≈ 0.90 carries ~5.8% false-pass chance, so a "first arm to pass" search over k arms has family-wise false-pass of up to ~1 − 0.942^k (≈ 16% for 3 arms) [computed]. A pass on dev should be confirmed on a fresh pre-registered draw. This matches the owner rule "judge on several fresh draws" (auto-memory, feedback 2026-11-23).
- **Sequential options** [computed]:
  - SPRT, H0 p0 = 0.90 vs H1 p1 = 0.95, α = 0.05, β = 0.20 (Wald boundaries):
    - log A = ln((1−β)/α) = 2.773 and log B = ln(β/(1−α)) = −1.558;
    - each pure moment adds ln(p1/p0) = +0.0541, each failure adds ln((1−p1)/(1−p0)) = −0.693, so **one failure costs ~12.8 pure moments**;
    - accept H1 after 52 straight pure moments; expected sample size ≈ 114 under H1 and ≈ 65 under H0.
  - With p1 = 0.96 the cost is 14.2 pures per failure, ASN ≈ 75 under H1 (43 straight pure to accept). With p1 = 0.97: 16.1 per failure, ASN ≈ 52 (38 straight pure).
  - SPRT tests "0.90 vs a chosen alternative", which is a different decision rule from "LB >= 0.90". A group-sequential design (e.g. looks at 100/200/300 with an alpha-spending function) keeps the LB framing. Both are protocol changes.
- **Cost of larger n is small in dollars.** The judge spend is ~$0.000137 per call (`EXPERIMENTS.md`, SYS-254). n=400 with 2 judges is about 800 calls ≈ $0.11 plus moment formation. The binding constraints are runtime and memory (the first SYS-254 run was killed at ~9.5 GB), not money.

### Gaps
- No sequential-design literature was retrieved in this session (Wald 1945; Jennison & Turnbull). The SPRT numbers are standard Wald formulas computed here.
- Whether 95 or 96 is the *intended* cut is an owner and contract question. The brief says 96, the code passes 95.

---

## 4. Sampling frame: all non-singleton vs displayed moments, uniform vs size-weighted, cluster-size effects, per-article vs per-cluster metrics

### Takeaway
Per-cluster purity (the fraction of sampled moments that are pure) depends heavily on the size mix. If each merge independently carries an error e, P(pure | m articles) ≈ (1 − e)^(m − 1). Uniform sampling of moments, article-weighted sampling and salience-filtered (displayed-only) sampling measure different quantities. The product-relevant one is purity of **what the reader sees**: displayed moments, weighted by display. BCubed precision is the standard per-article alternative and the only common metric satisfying all of Amigó et al.'s formal constraints. It gives partial credit, so it is a *different, more lenient bar* and can't silently replace "pure".

### Cited Findings
- BCubed precision and recall are the only common extrinsic clustering metrics that satisfy all four formal constraints (homogeneity, completeness, rag bag, cluster size vs quantity). BCubed precision of an item is the proportion of items in its cluster that share its category. — [Amigó, Gonzalo, Artiles, Verdejo, Information Retrieval 12(4), 2009](https://link.springer.com/content/pdf/10.1007/s10791-009-9106-z.pdf)
- **In-house:** the pre-registered sample is n = 100 non-singleton moments, stratified by entity prominence. Failures in the latest round: top tier 9, mid tier 4. Moments: 2,051 total, 845 with >= 2 articles (winner arm). Duplicate-moment rate 0.65. — `EXPERIMENTS.md` (SYS-254)

### Inferences [computed where numeric]
- **Size effect, P(pure | m) = (1 − e)^(m − 1):**

  | per-link error e | m=2 | m=3 | m=5 | m=8 | m=12 | m=20 |
  |---|---|---|---|---|---|---|
  | 0.01 | 0.99 | 0.98 | 0.961 | 0.932 | 0.895 | 0.826 |
  | 0.02 | 0.98 | 0.96 | 0.922 | 0.868 | 0.801 | 0.681 |
  | 0.03 | 0.97 | 0.941 | 0.885 | 0.808 | 0.715 | 0.561 |
  | 0.05 | 0.95 | 0.902 | 0.815 | 0.698 | 0.569 | 0.377 |

  - A uniform sample over non-singleton moments is dominated by 2-3 article moments when the size distribution is long-tailed, so it *flatters* purity relative to what readers see if the displayed, salient moments are the big ones.
  - Conversely, if the product displays mostly small moments, the all-moments frame over-weights big hidden moments.
  - Report purity **stratified by size bucket (2, 3-4, 5-9, 10+)** so the reader sees which regime fails. Separately, P(pure) under AND also falls with m because each judge sees more pairs to object to. That is another reason the measured false-fail rate should be size-stratified.
- **Displayed vs all.** A salience-filtered frame (moments the timeline actually shows) measures the product claim. "All non-singleton moments" measures the clustering algorithm. They can differ in either direction. Switching the frame changes the pre-registered population → **owner decision**. Reporting both is a diagnostic.
- **Per-article metrics:**
  - Article-weighted purity: the fraction of sampled *articles* whose moment is pure. It weights big clusters more and is usually lower than per-moment purity.
  - BCubed precision: for a moment with component sizes s_i, mean precision = Σ s_i² / (Σ s_i)². Examples: (9 + 1 intruder) → 0.82; (5 + 5) → 0.50; (4 + 1) → 0.68; (1 + 1) → 0.50; (18 + 2) → 0.82.
  - A 0.90 BCubed bar is **not** the same as 0.90 purity: one intruder in a 10-article moment counts as 82% precise, not 0%. BCubed also needs the judge to name *which* articles form the dominant occurrence, which changes the judging task. Adopting it as the gate is a definition change (owner). Reporting it as a diagnostic tells the owner whether failures are "one stray article" or "two equal events glued together", and those call for different fixes.
- **Stratification and weighting.** With strata by prominence, the pass statistic should be the stratum-weighted estimate with its stratified variance if strata are sampled disproportionately to the population. If the 100 are allocated proportionally, the simple Wilson bound is fine (slightly conservative).

### Gaps
- The actual size distribution of displayed vs sampled moments and the per-size failure rates weren't computed here (they need the run artefact `reports/timeline_eval/r7_search_dev.json`). This is the first diagnostic to run.
- The independence assumption behind (1 − e)^(m − 1) is a stylised model; real errors concentrate in the "central story with follow-ups" pattern.

---

## 5. Measurement validity: calibrating on realistic pure multi-angle moments; handling the rubric grey zone without moving the bar

### Takeaway
Current calibration only shows the panel can tell two unrelated events apart and doesn't split verbatim copies. It says nothing about the decisive case: real single-occurrence moments told from several angles and outlets. Build **script-verifiable silver anchors** for that case, and **grey-zone mixed anchors** (same story, different date/number/decision) for the other side, without hand labels. Then measure per-judge f and b, size-stratified, before any further build round. For the grey zone, use explicit decision rules, few-shot exemplars drawn from the anchors, and **evidence-required verdicts** (a "mixed" must quote the two conflicting spans, checked by a script). This reduces forced or hallucinated decisions while keeping "different decision/number/date = mixed" unchanged.

### Cited Findings
- GPT-4 forces same-event decisions when information is insufficient. — [Zhao et al., CoNLL 2023](https://aclanthology.org/2023.conll-1.38)
- Judges are sensitive to prompt complexity and length. — [Thakur et al. 2025](https://aclanthology.org/2025.gem-1.33)
- A "don't overthink" instruction changed GPT-4's kappa from 0.627 to 0.725 on NQ: prompt wording moves the judge's operating point. — [Verga et al. 2024](https://arxiv.org/html/2404.18796v2)
- Long chain-of-thought before the verdict mitigates harmful self-preference. — [arXiv 2504.03846](https://arxiv.org/html/2504.03846v3)
- Calibrated escalation (Trust-or-Escalate) only gives guarantees relative to a labelled calibration set. — [Jung et al. 2025](https://arxiv.org/abs/2407.18370)
- **In-house:** owner rule ADR-035 (2026-11-23): no owner hand checks; a semantic bar is a live run of the OPS-53 judge panel at the Wilson bound, measured on dev draws in an experiment before the build ticket. — `CLAUDE.md`; auto-memory "No hand checks"
- **In-house:** the strict merge prompt already carries the event_pair_guide rules verbatim. It scored 83/100, the same as the old prompt, so rubric parity between builder and grader was not the lever. — `EXPERIMENTS.md` (SYS-254 conclusion)

### Inferences (proposed designs)
- **Realistic pure anchors (to measure f, panel false-fail), constructed by rule, verified by script:**
  1. **Scheduled single-occurrence releases.** On BI rate-decision days, BPS monthly inflation/GDP releases, KPU result announcements, or an IDX corporate-action disclosure, collect articles from >= 3 outlets published within 24-48 h of the release. Keep only articles whose extracted numbers match the release value and which name the same issuer/official and date. By construction they describe one occurrence from several angles (quotes, analyst reactions, market reaction the same day).
  2. **Single-article fan-out.** For outlets that publish several pieces about one press conference (same speaker, same day, same venue), require a shared verbatim quote of >= N words across all members, so angles differ but the occurrence is provably one.
  - Each anchor's "pure" status is a factual script check (same date, same number, same speaker/issuer), so this fits ADR-035's "factual bar = script".
  - Target >= 200 anchors, stratified by size (2, 3-4, 5+), so f is measured with a usable upper and lower bound. With 0 false fails in 200, the one-sided Wilson UB on f is about 1.3% [Wilson formula, computed: z²/(n + z²) ≈ 2.706 / 202.7].
- **Grey-zone mixed anchors (to measure b, false pass, on the hard side):**
  - Splice two *real* occurrences of the **same story and entity** that the store dates differently (e.g. registration opens 17 Nov vs 27 Nov; dividend interim vs final; target 60% vs 80%).
  - Select them by a script that finds same-entity, same-event-type article pairs with conflicting extracted dates or numbers. These are much harder than today's two-event splices and show whether the 40/40 splice result generalises.
- **Anchor coverage.** The calibration gate should require minimum per-judge Se and Sp on *these* sets, not only kappa on easy ones. This adds to the calibration gate, so it is a protocol change for the gate but only a diagnostic if just reported.
- **Grey-zone handling that keeps the bar:**
  - **Decision rules as an ordered checklist.** The judge first extracts, per article: occurrence date, decision/action, key number(s), speaker. Then it applies: (i) any two articles with a conflicting decision/number/date for the same action → mixed; (ii) a later step on a different day (follow-up) → mixed; (iii) a reaction to the occurrence within the same days → same; (iv) missing information is not a conflict. Rule (iv) targets Zhao et al.'s forced-decision failure.
  - **Evidence-required mixed verdicts.** A mixed verdict must quote the two conflicting spans with article ids. A script checks that the spans exist verbatim and differ in a date or number field (for decision or speaker conflicts it checks existence only). A mixed vote whose evidence fails the check is re-asked once, then counted as stated. Count every evidence failure as an error rate, so judge hallucination is visible instead of silently failing pure moments.
  - **Few-shot exemplars** drawn from the anchor sets (never from the scored sample), fixed and versioned with the rubric.
  - Any change to the panel prompt is a new instrument. It has to be re-calibrated on the anchors, and comparisons across rounds must be on the same instrument version. The definition of mixed doesn't change, but changing how the grey zone is resolved is a rubric-interpretation choice, so the owner should sign off.
- **Third judge from a third family as a shadow (diagnostic, not gating).** Record its verdict on all 100, especially the splits. This gives a majority-of-3 figure, enables a Dawid-Skene-style estimate, and shows whether splits look like random noise or like a real grey zone.
- **Test-retest.** Re-run the panel on the same 100 with 2-3 seeds. Report the per-judge flip rate and the fraction of moments whose AND verdict flips. This is the empirical noise floor of the instrument.

### Gaps
- No public dataset of Indonesian same-event multi-outlet clusters was identified to serve as ready-made anchors. They have to be built from the store.
- Whether rule-constructed "release-day" anchors are as hard as organic pure moments is itself untested. Their size and angle mix should be matched to the sampled moments (by size bucket and outlet count).

---

## 6. Recommendations, sorted by whether they change the pre-registered protocol

### Takeaway
Diagnostics come first, because they decide whether a protocol change is even worth asking for. The current failures look method-real: at most ~5 of 13 could be noise, and even then the LB is 0.864. The most defensible protocol changes that keep "true purity >= 0.90 at 95% one-sided" are: a larger n (300-400) on a fresh draw, majority-of-3 or adjudicated aggregation, and a frame of displayed moments. Correcting the observed rate with Rogan-Gladen only helps once realistic anchors show a measurable panel false-fail rate.

### Cited Findings
- Majority voting over diverse judges improves human agreement over a single judge. — [Verga et al. 2024](https://arxiv.org/html/2404.18796v2)
- Rogan-Gladen correction and its Youden-index variance. — [PMC7358696](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7358696/)
- Hui-Walter needs >= 2 populations with differing prevalence for two tests. — [PMC4493568](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC4493568/)
- Wilson vs exact interval behaviour. — [Brown, Cai, DasGupta 2001](https://projecteuclid.org/euclid.ss/1009213286)

### Inferences
**Diagnostics only (no owner decision; add to the next experiment's report):**
- D1. Fix or confirm the "95 vs 96" discrepancy in the docs. The code with z = 1.645 passes 95/100; a test pinning `wilson_lower(95,100) >= 0.90` and `wilson_lower(94,100) < 0.90` would freeze the intended cut. *If the owner intended 96, that means z = 1.96 or Clopper-Pearson, and the code is the thing to change. That is a decision.*
- D2. Report real-moment inter-judge agreement and kappa every round (latest about 0.95 / 0.73; previous about 0.91 / 0.43), next to the anchor kappa.
- D3. Build the realistic-pure and grey-zone-mixed anchor sets (section 5). Report per-judge f and b with Wilson bounds, by size bucket.
- D4. Shadow third judge (third family) on all sampled moments. Report the majority-of-3 purity and LB beside the AND figure.
- D5. Test-retest flip rate of the panel on the same sample.
- D6. Purity by size bucket, article-weighted purity, BCubed precision, and purity on the displayed-moments subset.
- D7. A Rogan-Gladen corrected point estimate and conservative corrected LB (LB_obs / Se_upper), using Se from D3.
- D8. A Hui-Walter estimate across the top/mid tiers, flagged as assumption-laden.
- D9. Split-voter analysis: which judge is lenient, and whether deepseek is lenient on deepseek-merged moments (self-consistency risk).
- D10. Evidence-span validity rate for mixed verdicts, if the prompt is extended in an experiment arm.

**Changes to the pre-registered protocol (owner decision required):**
- P1. **Increase n** to 300 or 400 on a **fresh** draw: pass cut 279/300 (93.0%) or 370/400 (92.5%), true purity for 80% power 0.940 / 0.934, false-pass at p = 0.90 0.046 / 0.052. This keeps the bar and is the cleanest fix for the "needs ~96%" artefact.
- P2. **Aggregation:** majority of 3 judges (3 families), or adjudication of AND-splits by a third judge. Either cuts the panel false-fail rate from ≈ 2f to ≈ 3f². Don't use OR (either says pure), which roughly doubles the false-pass rate and weakens the bar.
- P3. **Gate on the error-corrected estimate.** Rogan-Gladen with Se/Sp from realistic anchors, propagated conservatively (Se upper bound) or by bootstrap over anchors and sample.
- P4. **Sampling frame:** displayed (salience-filtered) moments instead of all non-singleton moments, and/or size-weighted sampling. Pre-register which one is "the product's purity".
- P5. **Sequential or group-sequential design:** SPRT (0.90 vs 0.95: ASN ≈ 114, each failure costs ≈ 12.8 pures), or looks at 100/200/300 with alpha spending.
- P6. **Interval choice:** stay on Wilson z = 1.645 (slightly anti-conservative: 5.8% false-pass at n=100) or move to Clopper-Pearson (≤ 5% guaranteed; 96/100, 188/200, 279/300, 371/400).
- P7. **Rubric instrument change:** an ordered decision checklist, evidence-required mixed verdicts, fixed few-shot exemplars. The definition of mixed is unchanged, but this is a new instrument version, so it needs re-calibration and owner sign-off on the grey-zone resolution rules.
- P8. **BCubed precision as the gate metric** instead of all-or-nothing purity. Not recommended as a replacement, because it is a more lenient definition; recommended as a reported secondary metric (D6).

**Bottom line for the bar's attainability:**
- At n=100 with strict AND and no correction, a method needs about 96-97% true purity *and* a near-zero panel false-fail rate to pass with 80-90% probability.
- The current method's observed 83-87% sits 8-12 points below that. At most ~5 points of it are plausibly attributable to the instrument.
- Larger n, better aggregation and anchor-measured correction can recover a few points of artefact. They can't turn 87% into a pass without the method improving, which is consistent with the SYS-254 conclusion that the moment unit itself must change.

### Gaps
- Owner intent on 95 vs 96 is unknown.
- Whether `plain_mixing_rate <= 0.015` (observed 0.130; `EXPERIMENTS.md` SYS-254) would remain the binding constraint even after purity passes is outside this note's scope, but it is likely: 0.13 is about 9x the bar.

### Reproduction (computations above)
`newscrawler.core.judge_panel.wilson_upper` confirmed: LB(93) 0.8757, LB(94) 0.8882, LB(95) 0.9008, LB(96) 0.9138 at n = 100. Tables were produced with `scipy.stats.binom.sf` (power), `scipy.stats.beta.ppf(0.05, k, n−k+1)` (one-sided Clopper-Pearson LB), the Wilson formula above, the Rogan-Gladen formula, and Wald SPRT boundaries ln((1−β)/α) and ln(β/(1−α)). The scratch scripts were not kept in the repo; their logic is fully specified by the formulas in this note.

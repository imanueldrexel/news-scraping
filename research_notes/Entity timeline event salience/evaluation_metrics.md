# Evaluation metrics for news event clustering and entity timelines (label-free, LLM-judge gated)

Scope: which quality metrics to pre-register as ship gates and which to report only, for a feature that clusters one entity's news articles into "key moments" over time, each with a short LLM label. Constraints: no human labels, a frozen two-model LLM judge panel (strict AND), Cohen's kappa calibration on a small anchor set, and a one-sided 95% Wilson lower bound on a random sample. The owner's worst failure is "mixed-up moments" (two events in one cluster), and label faithfulness is a hard requirement. Researched 2026-11-24. Several primary PDFs were read in full by text extraction: Miranda 2018, Linger & Hajaiej 2020, Martschat & Markert 2017, Ghalandari & Ifrim 2020, Hu et al. 2024. The others are cited from abstracts or search snippets, as marked.

## Cluster-quality metrics: which need gold, which formal properties matter, and what news event-clustering systems report

### Takeaway
Every standard extrinsic metric (purity/inverse purity, pairwise P/R/F, B-cubed, NMI, ARI, V-measure, CEAF) needs gold clusters, so none can be computed directly here. What carries over is their *decomposition*. The precision side (homogeneity, B-cubed precision, pairwise precision) is exactly the owner's "mixed-up moments" failure. The recall side (completeness, B-cubed recall, CEAF-e) is fragmentation. Both sides can be estimated by sampling items and pairs and having the LLM panel judge them. Published systems on the standard news-stream benchmark sit at about 94% B-cubed precision. They over-fragment much more than they merge (cluster counts are 1.2–4x gold), so recall and fragmentation are where systems differ.

### Cited Findings
- Amigó, Gonzalo, Artiles & Verdejo, "A comparison of extrinsic clustering evaluation metrics based on formal constraints," *Information Retrieval* 12:461–486 (2009; DOI dated 2008). It defines four formal constraints and finds that **B-cubed precision and recall are the only metrics satisfying all of them**. It also extends B-cubed to overlapping clusters. — [Springer PDF](https://link.springer.com/content/pdf/10.1007/s10791-009-9106-z.pdf); [UNED record](https://portalcientifico.uned.es/documentos/5fa07b08299952440aae188b?lang=en)
- The four constraints are **cluster homogeneity**, **cluster completeness**, **rag bag** (putting a noise item into an already-mixed "miscellaneous" cluster should cost less than putting it into a clean cluster) and **cluster size vs. quantity** (a small error in a big cluster should cost less than many small errors). Citing literature reports that entropy-based measures and the Rand index fail some of them. — [UNED record / dblp summary](https://dblp.uni-trier.de/rec/journals/ir/AmigoGAV09a.html); [arXiv 1510.01714 discussing the constraints](https://arxiv.org/pdf/1510.01714)
- Miranda, Znotiņš, Cohen & Barzdins, "Multilingual Clustering of Streaming News," EMNLP 2018. Its metric is **pairwise** P/R/F1: tp = correctly clustered-together document pairs, fp = incorrectly clustered-together pairs, fn = incorrectly not-clustered-together pairs. The test sets have English 8,726 docs / 222 clusters, German 2,101 / 118 and Spanish 2,177 / 149. The best system scored English F1 94.1 (P 98.2 / R 90.3), German 97.1 (99.9 / 94.5) and Spanish 94.2 (97.0 / 91.6). The CluStream baseline scored English 79.0 (P 98.6 / R 65.9). Gains came mainly from **recall**, because precision was already near ceiling. Timestamp features alone gave P 44.5 / R 97.6. — [arXiv 1809.00540](https://arxiv.org/pdf/1809.00540); [ACL D18-1483](https://aclanthology.org/D18-1483/)
- Linger & Hajaiej, "Batch Clustering for Multilingual News Streaming" (2020), use the same dataset and report **both standard F1 and B-cubed F1** (citing Amigó). They tune thresholds by grid search maximising the average of the two. Their method beats Miranda et al. on German by 1.51 F1 and 1.08 B-cubed F1, and on English it ranks second on B-cubed behind Staykovski et al. 2019. — [arXiv 2004.08123](https://arxiv.org/pdf/2004.08123)
- Saravanakumar, Ballesteros, Chandrasekaran & McKeown, "Event-Driven News Stream Clustering using Entity-Aware Contextual Embeddings," EACL 2021. It uses the English subset of Miranda's data (20,959 articles; 222 gold test clusters). The primary metric is B-cubed P/R/F1, which the authors note is article-level and *weights large clusters more*. They add **CEAF-e**, which weights every cluster equally through a one-to-one Kuhn–Munkres alignment, "so fragmentation and coalescing are penalized". Table 2 also reports CEAF-m, MUC, BLANC, V-measure, ARI, AMI and Fowlkes–Mallows. — [arXiv 2101.11059 (ar5iv)](https://ar5iv.arxiv.org/html/2101.11059); [ACL 2021.eacl-main.198](https://aclanthology.org/2021.eacl-main.198/)
- Saravanakumar et al. Table 1 (B-cubed; gold = 222 clusters):

  | System | #clusters | P | R | F1 |
  |---|---|---|---|---|
  | Laban & Hearst 2017 | 873 | 94.37 | 85.58 | 89.76 |
  | Miranda 2018 | 326 | 94.27 | 90.25 | 92.36 |
  | Staykovski 2019 | 484 | 95.16 | 93.66 | 94.41 |
  | Linger & Hajaiej 2020 | 298 | 94.19 | 93.55 | 93.86 |
  | Saravanakumar 2021 | 276 (312±27 over 5 runs) | 94.28 | 95.25 | 94.76 |

  CEAF-e is much lower than B-cubed for the same systems (76.93 vs. Miranda's 69.57), because it exposes fragmentation of small events. Dense embeddings alone (E-S-BERT) scored only P 79.76 / R 60.77. When temporal order was removed, unrelated clusters merged; the paper's example is a Qatar World Cup cluster absorbing a Celtics game. — [ar5iv 2101.11059](https://ar5iv.arxiv.org/html/2101.11059)
- Hu, Moon & Ng, "From Moments to Milestones: Incremental Timeline Summarization Leveraging LLMs," ACL 2024. An LLM does **pairwise membership classification** ("does this new item belong to this event/timeline?") to build an event graph, and clusters are its connected components. Event clustering on CrisisLTLSum scored about P 87–90 / R 80–82 / F1 82 (Global 87.27/82.10/82.54; Retrieval 89.63/79.74/81.94). They also apply a same-date heuristic to candidates. — [ACL 2024.acl-long (PDF via ACL Anthology)](https://aclanthology.org/2024.acl-long.390.pdf)

### Inferences
- Mapping to the owner's failure modes. A "mixed-up moment" is a **homogeneity / precision** error (B-cubed precision, pairwise precision, purity). A "split moment" is a **completeness / recall** error (B-cubed recall, inverse purity, CEAF-e, cluster-count ratio). NMI, ARI and V-measure fold both into one number and cannot tell the owner *which* failure happened, so they make poor gates.
- B-cubed precision has a natural gold-free estimator. Sample an article uniformly, sample a second article from its cluster, and ask the panel "same event?". The expected "yes" rate is B-cubed-style item precision; B-cubed precision averages per-item precision over items. This weights by article, so big clusters dominate, which Saravanakumar et al. flag. A *per-cluster* sample ("is this moment a single event?") is the CEAF-e-like, cluster-equal view, and is closer to what a reader experiences (each moment is one row on the page).
- Benchmark context. Published precision is about 94–98% on clean English event-clustering data. A gate of ≥0.90 *lower bound* on a per-moment single-event rate is therefore demanding but in line with the state of the art. A ≥0.95 lower bound would need very few observed failures (see the statistics section).
- Over-fragmentation is the typical failure of these systems: every row produced more clusters than gold, up to 4x. For a reader-facing timeline that means duplicate moments, which supports reporting a fragmentation metric even if it is not gated.

### Gaps
- The full table of which metric family satisfies which Amigó constraint was not read; only "B-cubed alone satisfies all four" is confirmed. Per-family details (e.g. purity failing homogeneity) are from memory, unverified, and should not be quoted.
- No Indonesian-language event-clustering benchmark with reported B-cubed values was found.
- No published values were found for "entity-centric" clustering (all articles mentioning one entity), which is harder than general stream clustering because every article shares the entity.

## TDT metrics: detection cost, topic- vs story-weighting, link detection, and how they map to mixed vs split errors

### Takeaway
TDT scores every task as a detection problem. It combines P_miss and P_fa into a cost C_det = C_miss·P_miss·P_target + C_fa·P_fa·(1−P_target), usually normalised and reported topic-weighted. Link detection, which asks whether two stories discuss the same topic, is a direct precedent for a pairwise "same event?" judge. For this product, P_fa on within-cluster pairs is the "mixed" rate and P_miss on same-event pairs split across clusters is the "split" rate. Keep them separate instead of folding them into one weighted cost, because the owner has already declared the cost asymmetry: mixed is worse.

### Cited Findings
- The NIST TDT2 overview measures detection by miss and false-alarm probabilities combined into one detection cost, with per-error costs and a priori target probabilities. TDT2 set C_miss = C_fa = 1. — [Fiscus et al., Eurospeech 1999 (ISCA archive)](https://www.isca-archive.org/eurospeech_1999/fiscus99_eurospeech.pdf) (search snippet; PDF not read in full)
- The cost function is a linear combination: C_det = C_miss·P_miss·P(target) + C_fa·P_fa·(1−P(target)). Later TDT practice penalised misses more heavily than false alarms (C_miss = 1, C_fa = 0.1). — [UMass CIIR paper id 261](https://ciir-publications.cs.umass.edu/pub/web/getpdf.php?id=261); [UMass CIIR id 297](https://ciir-publications.cs.umass.edu/pub/web/getpdf.php?id=297) (search snippets)
- The official TDT cost assumes a **constant** P(target) across topics, which is known to be wrong because topic sizes vary. TDT papers report the **topic-weighted** normalised minimum detection cost ("TW Min DET Norm(Cost)"), and recent work still uses the official TDT3 scripts for it. — [UMass id 261](https://ciir-publications.cs.umass.edu/pub/web/getpdf.php?id=261); [arXiv 2208.01340](https://arxiv.org/pdf/2208.01340) (search snippets)
- TDT 2004 introduced hierarchical topic detection with an added "travel cost". — [TNO HTD paper](https://liacs.leidenuniv.nl/~kraaijw/pubs/Year/papers/TNO-HTD-paper.pdf) (search snippet)

### Inferences
- Topic-weighted vs. story-weighted is the same choice as per-cluster vs. per-article (CEAF-e vs. B-cubed). Topic-weighting averages error rates per topic, so small topics count equally. Story-weighting pools stories, so big topics dominate. For an entity page, "moment-weighted" (topic-weighted) better matches what the reader sees.
- TDT's miss-heavy cost (C_miss > C_fa) reflects a *tracking* use case, where missing a story is bad. This product's owner has the opposite preference: a false link (mixed moment) is worse than a miss (split). This argues against adopting C_det as is. If a single cost is wanted, invert the weights, but gating the two rates separately is clearer.
- Link detection (story pair → same topic?) is the TDT ancestor of the LLM pairwise protocol in the LLM-as-judge section below.

### Gaps
- The NIST TDT 2002–2004 evaluation plan PDFs (exact P_target = 0.02 and C_fa = 0.1 normalisation, and the formal topic-weighted vs. story-weighted definitions) were not retrieved; the parameter values above are from secondary snippets only. The commonly quoted P_target = 0.02 could not be confirmed from a fetched source.

## Timeline summarization metrics: concat / agreement / alignment ROUGE, date-F1, and relevance for short titles

### Takeaway
Martschat & Markert (2017) showed that concat ROUGE is blind to merged and shifted dates. They proposed alignment-based ROUGE (align, align+, align+ m:1, implemented in the `tilse` toolkit) and, with Date-F1, it became the standard pair. All of these need a reference timeline, and scores on entity timelines are very low: Date-F1 is about 0.2 and AR1-F about 0.06 on Ghalandari & Ifrim's ENTITIES dataset. ROUGE against a reference is not usable here (no gold) and is not meaningful for 5–10-word labels. Two ideas transfer: **date selection** ("are the chosen moments the important dates?") and the **adjacent-dates redundancy ratio**, which is a gold-free fragmentation proxy.

### Cited Findings
- Martschat & Markert, "Improving ROUGE for Timeline Summarization," EACL 2017 (short), pp. 285–290. **concat** concatenates all daily summaries and loses date information. **agreement** compares only summaries for identical dates. **align** finds an injective date alignment with cost 1 − 1/(|d_r − d_s| + 1). **align+** multiplies that cost by (1 − ROUGE-1 F1) between the daily summaries. **align+ m:1** drops injectivity (many-to-one). — [ACL E17-2046](https://aclanthology.org/E17-2046/)
- Their sanity tests on timeline17 (Remove / Add / Merge / Shift k days) found concat **insensitive to merging and date shifting** (ΔF1 = 0.000). agreement dropped 0.887 for a one-day shift and barely separated 1-day from 5-day shifts (0.887 vs 0.927). align+ gave graded drops (0.500 → 0.833). Only the alignment metrics passed all tests. — [ACL E17-2046](https://aclanthology.org/E17-2046/)
- Ghalandari & Ifrim, "Examining the State-of-the-Art in News Timeline Summarization," ACL 2020. The standard evaluation is **alignment-based ROUGE-1/2 F1 (AR1-F, AR2-F) plus Date-F1**, following Martschat & Markert 2018. They introduce **ENTITIES**: 47 entity timelines (ground truth from CNN Fast Facts) spanning up to about 12 years. — [arXiv 2005.10107](https://arxiv.org/pdf/2005.10107v1.pdf)
- Ghalandari & Ifrim Table 4 (ENTITIES): the best system DATEWISE scored AR1-F 0.057, AR2-F 0.017, Date-F1 0.205. The Date Oracle reached Date-F1 0.757 and the Full Oracle AR1-F 0.232. On T17 the best Date-F1 was about 0.544, and on CRISIS about 0.295. — [arXiv 2005.10107](https://arxiv.org/pdf/2005.10107v1.pdf)
- Ghalandari & Ifrim §6.4: system timelines contain many **adjacent dates** (one day apart) that "often tend to refer to the same event and introduce redundancy". They measure the proportion of chronologically consecutive date pairs that are one day apart. On ENTITIES, ground truth is 0.03, MARTSCHAT 2018 0.18, DATEWISE 0.30 and CLUST 0.05. Forcing DATEWISE to avoid adjacent dates *lowered* all metrics, so the authors warn that "high redundancy is a safer strategy for optimizing TLS metrics" and advise care with automated TLS metrics. — [arXiv 2005.10107](https://arxiv.org/pdf/2005.10107v1.pdf)
- Ghalandari & Ifrim §6.5: building date summaries from **titles only** raises AR precision at the cost of recall. — [arXiv 2005.10107](https://arxiv.org/pdf/2005.10107v1.pdf)
- Hu et al. 2024 (LLM-TLS) still evaluate topic TLS with AR (Martschat & Markert 2017) and Date-F1. Event-TLS clustering is evaluated by aligning each gold timeline to the generated one by maximum item overlap, then P/R/F1. — [ACL 2024 PDF](https://aclanthology.org/2024.acl-long.390.pdf)

### Inferences
- ROUGE-family metrics should be **neither gated nor reported** for this feature. There is no reference timeline, the labels are short, and even with references ROUGE ignores faithfulness. A label can share n-grams with a reference and still state a wrong number.
- The adjacent-moment redundancy ratio is gold-free and cheap. For each entity, compute the share of consecutive moments less than N days apart, then have the panel judge a sample of those adjacent pairs for "same event?". The second step turns the proxy into an estimated duplicate rate. The ENTITIES ground-truth ratio of 0.03 vs. systems' 0.18–0.30 suggests the scale of the redundancy to expect.
- Date-F1 needs reference dates, but a gold-free stand-in exists: check that each moment's displayed date falls inside the publication-date span of its member articles. That is a deterministic script (`live:`-checkable), not a judge task.

### Gaps
- The `tilse` toolkit repository was not fetched, so its exact API and defaults are unconfirmed; it is known only as the reference implementation of these metrics from the Martschat & Markert line of work.
- No published work was found on evaluating *short title-like labels* for timeline moments specifically; the closest is headline hallucination detection, covered in the LLM-as-judge section below.

## Duplicate / fragmentation rate and salient-event recall: how measured

### Takeaway
In the literature, fragmentation is measured with gold: cluster-count ratio vs. gold, CEAF-e, and B-cubed recall. Redundancy is measured gold-free with the adjacent-dates ratio. Salient-event recall is measured as Date-F1 or recall against a reference timeline such as CNN Fast Facts or Wikipedia. Without gold, fragmentation can be estimated by a panel judging sampled *adjacent or nearest-neighbour cluster pairs*. Salient-event recall has no clean gold-free estimator, so it should be report-only.

### Cited Findings
- Cluster-count ratio as a fragmentation signal: systems produced 276–873 clusters vs. 222 gold. Saravanakumar et al. claim a "79.4% reduction in erroneous extra clusters" over Staykovski et al. and argue that B-cubed under-penalises fragmentation of small events, which motivated CEAF-e. — [ar5iv 2101.11059](https://ar5iv.arxiv.org/html/2101.11059)
- Adjacent-date redundancy proportion (ground truth 0.03–0.45 depending on dataset; T17 ground truth is 0.45 because its timelines are dense). — [Ghalandari & Ifrim 2020](https://arxiv.org/pdf/2005.10107v1.pdf)
- Salient-event recall in TLS = Date-F1 / AR recall against a reference timeline (CNN Fast Facts for ENTITIES). — [Ghalandari & Ifrim 2020](https://arxiv.org/pdf/2005.10107v1.pdf)
- Hu et al. 2024 rank events for "milestone" selection by connected-node count, i.e. coverage volume, as a salience proxy. — [ACL 2024 PDF](https://aclanthology.org/2024.acl-long.390.pdf)

### Inferences
- **Gold-free fragmentation (duplicate-moment) rate.** For each sampled moment, take its nearest neighbouring moment of the same entity (by date or by centroid similarity) and ask the panel "do these two describe the same event?". The rate of "yes" estimates how often a moment has a duplicate. It is biased upward relative to a random pair, which is intended: it targets the likeliest duplicates.
- **Salient-event recall** has no gold-free estimator. Options, all report-only:
  - recall of the entity's top-k most-covered article groups (by portal count) among the moments shown;
  - recall against an external structured source where one exists (for listed companies, IDX corporate-action disclosures or the existing `listed_companies` data);
  - an LLM-proposed "key events" list from top headlines, which is circular and only weakly informative.
- Salience is subjective and the owner forbids hand labels. Gating recall would require a judged bar measured in an experiment first, which matches the repo's ADR-035 rule. For v1, report it.

### Gaps
- No published gold-free estimator of salient-event recall for news timelines was found.
- No source was found that reports a "duplicate rate" for news event clusters as a named metric; the adjacent-dates ratio is the closest published analogue.

## Label-free / LLM-as-judge evaluation: coherence, intruder and pairwise "same event?" tasks, agreement with humans, biases, protocol, and title faithfulness

### Takeaway
There is reasonable evidence that strong LLMs judge pairwise event identity about as well as *trained* annotators. They beat crowdworkers, but they are overconfident. LLM coherence ratings track humans, but word-intrusion accuracy matching humans did not translate into better correlation. Known judge biases include position, verbosity and self-preference. Recommended protocol: pairwise "same event?" judgments on within-cluster pairs to estimate precision (the gate), adjacent-cluster pairs to estimate fragmentation (report), and per-label faithfulness against the member articles as an NLI-style premise–hypothesis check (the gate). Back it with deterministic entity and number overlap checks.

### Cited Findings
- Zhao, Xue & Min, "Cross-Document Event Coreference Resolution: Instruct Humans or Instruct GPT?", CoNLL 2023. CDEC is framed as classification over **pairs of events**, each a decontextualised sentence. **Zero-shot GPT-4 clearly outperformed crowdworkers and performed comparably to trained annotators.** GPT-4 "exhibits tendencies of being overly confident" and forces decisions when the information is insufficient. The authors recommend LLMs combined with trained annotators. — [ACL 2023.conll-1.38](https://aclanthology.org/2023.conll-1.38/)
- Ahmed et al. (LREC-COLING 2024) evaluate GPT-4 zero/few-shot on ECB+ via cross-document AMR and note that pairwise LLM prompting is costly. Min et al. 2024 find LLMs "do reasonably" zero/few-shot but trail supervised small models substantially on harder event tasks. — [arXiv 2404.08656](https://arxiv.org/pdf/2404.08656); [arXiv 2406.02148](https://www.arxiv.org/pdf/2406.02148) (search snippets)
- Hu et al. 2024 used LLM pairwise membership decisions as the clustering mechanism itself: P 87–90 / R 80–82 on CrisisLTLSum. This is evidence that an LLM "does item X belong to event Y?" decision is reasonably precise. — [ACL 2024 PDF](https://aclanthology.org/2024.acl-long.390.pdf)
- Stammbach et al., "Revisiting Automated Topic Model Evaluation with LLMs," EMNLP 2023. LLM coherence ratings of topic word sets agree with humans better than other automated metrics, approaching inter-annotator agreement. On **word intrusion**, human and LLM accuracy were close (71.2% vs 72.2%), but the LLM's intrusion results did not correlate with humans significantly better than NPMI/C_v. — [ACL 2023.emnlp-main.581](https://preview.aclanthology.org/naacl24-info/2023.emnlp-main.581); [arXiv 2305.12152](https://arxiv.org/pdf/2305.12152v1)
- Label-free LLM cluster judging in practice: Dial-In LLM (2024) uses an LLM to judge whether each cluster is coherent and reports the share judged good. It uses **a different evaluator model for the final score to avoid bias**. ProxAnn (2025) proposes an LLM approximation of a use-oriented human protocol for document clustering and argues that standard automated metrics correlate poorly with humans. — [arXiv 2412.09049](https://arxiv.org/pdf/2412.09049); [arXiv 2507.00828](https://arxiv.org/pdf/2507.00828)
- Zheng et al., "Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena," NeurIPS 2023. A strong LLM judge reaches **>80% agreement with experts and crowds, the same level humans reach with each other**. Documented biases are **position**, **verbosity**, **self-enhancement** (preferring its own outputs) and limited reasoning on maths. Some are mitigable, e.g. by swapping order. — [arXiv 2306.05685](https://arxiv.org/abs/2306.05685)
- Headline faithfulness as NLI: ExHalder (WWW 2023) treats the **headline as hypothesis and the article as premise**, pretrains on NLI and generates explanations. Removing the NLI pretraining hurts detection. — [arXiv 2302.05852](https://arxiv.org/pdf/2302.05852); [Google Research](https://research.google/pubs/why-is-this-misleading-detecting-news-headline-hallucinations-with-explanations/)
- A multilingual fine-grained headline hallucination dataset (Findings 2024): 11,469 examples in 5 languages (no Indonesian), with fine-grained reasons such as **incorrect number** or **opinion presented as fact**. The motivation is that a coarse label cannot pinpoint the error type. — [arXiv 2407.15975](https://arxiv.org/html/2407.15975v1); [ACL 2024.findings-emnlp.461](https://aclanthology.org/2024.findings-emnlp.461.pdf)
- Earlier headline truthfulness work (2020) quantifies untruthfulness via input–output word overlap and notes that ROUGE did not move while truthfulness improved, so ROUGE is blind to faithfulness. — [arXiv 2005.00882](https://arxiv.org/pdf/2005.00882v1)
- Cohen's kappa interpretation and its limits as an agreement statistic (kappa can be low despite high percent agreement when prevalence is skewed). — [McHugh 2012, Biochemia Medica (PMC)](https://pmc.ncbi.nlm.nih.gov/articles/PMC3900052/)

### Inferences
- **Recommended judge tasks** (frozen prompts, two models, strict AND = both must say PASS):
  1. **Moment purity (gate).** The unit is a moment. Show the panel the moment's member headlines plus lead paragraphs, ask "do all of these report the same single event? If not, which items are off-event?", and score PASS only if both judges say single-event. This is the per-cluster (CEAF-e / topic-weighted) view of the owner's worst failure. Clusters too big for one prompt can be judged by **K sampled pairs against the cluster medoid**, failing the moment if any pair is judged different. This is a pairwise TDT-link-style design, closest to Zhao 2023, where GPT-4 ≈ trained annotators.
  2. **Pairwise precision (diagnostic, report).** Sample an article uniformly, then a co-member, and judge "same event?". This estimates article-weighted (B-cubed-like) precision, for comparison with the 94–98% literature range.
  3. **Fragmentation (report).** For a moment and its nearest same-entity neighbour, ask "same event?". The rate is the duplicate-moment rate.
  4. **Label faithfulness (gate).** Use the label as hypothesis and the concatenated member articles (or the top-3 by centrality) as premise, ExHalder style. Ask "is every claim in the label supported by these articles (entities, numbers, direction of change, date)?" and also "does the label describe the event the cluster is about?". Run deterministic pre-checks before the judge: every number and named entity in the label must appear in a member article. This is cheap, the repo already does it for summaries (SYS-87 compares numbers by value), and it catches the "incorrect number" class the 2024 dataset singles out.
- **Biases to control.**
  - Self-preference: neither judge should be the model that generated the labels or did the clustering, as in Dial-In's separate-evaluator rule.
  - Position: randomise item order within a cluster, and swap pair order on a subset.
  - Overconfidence and forced decisions (Zhao 2023): allow an "insufficient information" answer and treat it as FAIL under strict combination.
- **Strict AND is conservative.** It deflates the observed pass rate relative to truth whenever either judge has false-fail errors. For a *pass* gate this is the safe direction: a lower bound computed on strict-AND outcomes is a lower bound on a stricter criterion. It also means the bar is harder to clear, so measure the panel's anchor-set sensitivity first. Concretely, if judges reject truly pure moments at rate f, the expected observed pass rate is about (1 − f)·p_true, so f must be small (≤ 2–3%) for a 0.90 bar to be reachable. This is arithmetic, not a cited result.
- **Kappa calibration caveat.** If nearly all anchor moments are pure, kappa can be low even with high raw agreement (McHugh 2012). Build the anchor set with a deliberate mix of known-mixed moments, which can be constructed synthetically by splicing two different events' articles, plus known-pure ones. Report per-class agreement (sensitivity on mixed, specificity on pure) alongside kappa. Synthetic mixes are also a cheap **mutation test** of the judge: the panel must catch, say, ≥ 95% of spliced moments.

### Gaps
- No exact human-agreement figures (kappa or accuracy) were retrieved for GPT-4-class models on pairwise event coreference; Zhao 2023's abstract gives only qualitative comparisons.
- No study was found of LLM judges on **Indonesian** event identity or headline faithfulness. The multilingual headline dataset excludes Indonesian.
- No source directly compares entity/number-overlap heuristics with NLI or LLM judges for headline faithfulness.
- QA-based faithfulness metrics (QAGS, QuestEval) were not researched in this pass; they are designed for longer summaries and are likely overkill for 5–10-word labels.

## Statistics: Wilson lower bounds, sample sizes for ≥0.90 / ≥0.95, and sampling designs

### Takeaway
With a one-sided 95% Wilson lower bound (z = 1.645), a bar of LB ≥ 0.90 needs n = 25 with zero failures, n = 58 tolerating 2 failures, or n = 100 tolerating 5. LB ≥ 0.95 needs n = 52 with zero failures, n = 118 tolerating 2, or n = 202 tolerating 5. Sample the unit the claim is about (moments for purity, labels for faithfulness), uniformly at random over moments in the release, stratified by entity prominence so that a few big entities cannot dominate. Pre-register n and the allowed failure count.

### Cited Findings
- The Wilson score interval is recommended over the Wald interval for binomial proportions, especially near 0 or 1 and at small n, because Wald coverage is erratic there. — [Brown, Cai & DasGupta 2001, *Statistical Science* 16(2)](https://projecteuclid.org/journals/statistical-science/volume-16/issue-2/Interval-Estimation-for-a-Binomial-Proportion/10.1214/ss/1009213286.full)

### Inferences
- **Computed sample-size table.** I computed this myself with the one-sided Wilson lower bound, z = 1.6449, using a script in the session scratchpad. "Failures" means the maximum number of FAILs that still clears the bar at that n.

  | Bar (one-sided 95% Wilson LB) | 0 fails | 1 fail | 2 fails | 3 fails | 4 fails | 5 fails |
  |---|---|---|---|---|---|---|
  | ≥ 0.90 | n ≥ 25 | 42 | 58 | 72 | 86 | 100 |
  | ≥ 0.95 | n ≥ 52 | 87 | 118 | 147 | 175 | 202 |

  Rough rule: clearing LB ≥ 0.90 needs a true rate of about 95% at n ≈ 100, or about 97% at n ≈ 58. Clearing LB ≥ 0.95 needs a true rate of about 98–99% and n ≈ 90–150. A true rate of 92% needs about 600 samples to clear LB 0.90, so a borderline system will not pass on a small sample, which is the intended behaviour of a lower-bound gate.
- **Unit of sampling.**
  - Purity gate: **moments** sampled uniformly from all moments shown on entity pages in the evaluated build. This is cluster-weighted and matches what readers see; it also prevents a few giant clusters from carrying the estimate, as they would in B-cubed.
  - Faithfulness gate: **labels**, one per moment, which can be the same sample as the purity gate. One draw then feeds both gates and halves judging cost.
  - Pairwise diagnostics: pairs, with at most one pair per moment, so the Wilson binomial assumption (independent trials) is not violated by many correlated pairs from one cluster. If several pairs per cluster are used, compute a cluster-level verdict, or treat the result as a clustered sample and the plain Wilson bound as optimistic.
- **Stratification.** Stratify by entity prominence, for example three tiers by article count. Allocate proportionally for the gate, or apply the bar per tier if the owner wants "no tier below 0.90", which roughly triples n. Big entities have big, merge-prone clusters; tail entities have tiny clusters that are trivially pure. An unstratified sample dominated by tail entities would overstate purity. **Exclude singleton moments** from the purity sample, or report them separately: a one-article moment is pure by construction and inflates the rate.
- **Dev/test discipline** (matches ADR-035 in this repo): measure the panel and the bar on dev draws first, then pre-register (bar, n, max fails, sampling frame, prompts, model IDs) before the build ticket's gate run. Re-draw fresh for each gate run instead of reusing a sample the system was tuned on.

### Gaps
- No source was found on applying Wilson bounds to LLM-judge outcomes with judge error explicitly modelled, e.g. a Rogan–Gladen-style correction for judge sensitivity/specificity. The adjustment above is my own arithmetic.
- No sourced convention was found for a "kappa floor" for LLM-judge calibration; this repo's OPS-55 sets its own.

## Recommendation: which metrics to gate (with thresholds and sample sizes) and which to report

### Takeaway
Gate exactly two things, each with a pre-registered n and failure allowance on one shared random sample of non-singleton moments stratified by entity prominence:
1. **Moment purity** (single-event rate under strict two-judge AND): one-sided 95% Wilson LB ≥ 0.90, n = 100 moments, ≤ 5 failures.
2. **Label faithfulness** (deterministic entity/number pre-check, then strict-AND judge): Wilson LB ≥ 0.95, n = 118 labels, ≤ 2 failures, or n = 100 if the owner accepts ≤ 1 failure at n = 87.

Report fragmentation/duplicate rate, pairwise (B-cubed-like) precision, salient-event coverage, the adjacent-moment ratio, cluster-size and singleton distributions, and judge calibration stats, without gating on any of them.

### Cited Findings
- Precision-side metrics are where published news event-clustering systems are already near ceiling (B-cubed P ≈ 94–95%; pairwise P 97–99%), so a 0.90 lower bound is state-of-the-art-consistent. — [Saravanakumar et al. 2021](https://ar5iv.arxiv.org/html/2101.11059); [Miranda et al. 2018](https://arxiv.org/pdf/1809.00540)
- Systems over-fragment far more than they merge (cluster counts 1.2–4x gold), and fragmentation is best captured by cluster-equal metrics (CEAF-e). — [Saravanakumar et al. 2021](https://ar5iv.arxiv.org/html/2101.11059)
- Automated timeline metrics reward redundancy, and the authors advise qualitative checks. — [Ghalandari & Ifrim 2020](https://arxiv.org/pdf/2005.10107v1.pdf)
- Pairwise LLM event judgments are comparable to trained annotators but overconfident; headline faithfulness is well framed as NLI over the article premise; number errors are a distinct, common hallucination class. — [Zhao et al. 2023](https://aclanthology.org/2023.conll-1.38/); [ExHalder 2023](https://arxiv.org/pdf/2302.05852); [Multilingual headline hallucination 2024](https://arxiv.org/html/2407.15975v1)

### Inferences
- **Why these two gates.** They are the two failures the owner named as unacceptable. Both are *precision-type* properties that a judge can check locally on one moment without a reference timeline. Recall-type properties (salience coverage, fragmentation) need a reference or a global view, and an LLM judge cannot estimate them without circularity, so they are report-only in v1.
- **Purity gate details.**
  - The PASS criterion is that both judges independently say every member article reports the same event. A moment over K articles is judged against its medoid, failing if any article is off-event; with K ≤ 8, judge them all.
  - n = 100 with ≤ 5 fails gives LB ≥ 0.90. A cheaper first look is n = 58 with ≤ 2 fails. Use the larger n for the ship decision because it is far less likely to fail a genuinely ~95%-pure system by chance.
  - Pre-condition: on the anchor set, the panel must flag ≥ 95% of synthetically spliced two-event moments and false-fail ≤ 3% of anchor-pure moments. Otherwise the strict-AND deflation makes the bar unreachable or the gate blind.
- **Faithfulness gate details.**
  - A deterministic pre-check runs first: every digit token and every named entity in the label must occur in at least one member article, and any failure is an automatic FAIL. Then the strict-AND judge rules on support (premise = member articles) and on aboutness (the label names the cluster's event, not a side detail).
  - The bar is LB ≥ 0.95, higher than purity because a wrong label is a visible factual error. n = 118 with ≤ 2 fails, or n = 87 with ≤ 1 fail.
  - Reuse the purity sample's moments, so one draw serves both gates.
- **Report-only metrics.** Pre-registered so they cannot be cherry-picked:
  - **Duplicate-moment rate**: panel "same event?" on each sampled moment vs. its nearest same-entity neighbour, with a Wilson interval. This is the leading candidate for a v2 gate once a bar has been measured, e.g. LB of the non-duplicate rate ≥ 0.85.
  - **Article-weighted pairwise precision**: one pair per sampled article, for comparison with the literature.
  - **Adjacent-moment ratio**: the share of consecutive moments ≤ 1–2 days apart, against the ~0.03 seen in ENTITIES ground truth.
  - **Cluster-size distribution and singleton share**: moments per entity and articles per moment.
  - **Date sanity**: the moment's date lies within its members' publication span, as a deterministic script that could become a cheap `live:` gate.
  - **Salient coverage proxy**: share of the entity's top-k most-covered (multi-portal) article groups that appear as moments.
  - **Judge calibration**: kappa, per-class agreement on anchors, and the rate of disagreement between the two judges (a high disagreement rate signals ambiguous items).
- **Do not use as gates or reports.** NMI, ARI, V-measure and C_det all need gold and conflate mixed with split. ROUGE (concat, agreement or alignment) needs references and is meaningless for short labels.

### Gaps
- The proposed thresholds (0.90 / 0.95) are justified by literature ceilings and the owner's priorities, not by a measured run of this system. Per the repo's ADR-035, they should be confirmed on dev draws in an experiment before the build ticket's gate.
- No evidence was found on how the panel's judgments behave on Indonesian text specifically; the anchor-set calibration is the only safeguard.

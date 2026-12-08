# Benchmarks and agreement: how pure can "same real-world event" clusters get?

Scope: published precision/purity numbers for cross-document event coreference (CDEC), news story clustering and timeline summarization (TLS); human and LLM agreement on "same event"; what this implies for a 96/100 strict-AND two-LLM purity bar (Wilson 95% LB >= 0.90 at n=100).

Metric legend used below:
- **pairwise**: precision over document/mention pairs placed together;
- **B3 (B-cubed)**: mention/document-level average of the fraction of each item's cluster-mates that are correct, so B3 P = 88 does NOT mean 88% of clusters are pure;
- **CoNLL F1**: mean of MUC, B3 and CEAF-e F1;
- **LEA**: link-based entity-aware metric;
- **cluster-level**: a whole cluster judged pure or not, which is the project's metric.

No paper found reports the project's exact metric: the share of clusters in which every member reports the same occurrence, judged per cluster.

Arithmetic check on the bar: with n = 100, z = 1.96, the Wilson lower bound is 0.9016 at 96/100 and 0.8883 at 95/100. The gate therefore needs at least 96 clusters out of 100 that both judges call pure.

## Q1. Cross-document event coreference: system precision/recall on ECB+, GVC, FCC, WEC-Eng, and the "same type, different instance" difficulty

### Takeaway
On gold mentions, the best fine-tuned CDEC systems reach about 86-88 B3 precision on ECB+ and GVC. On FCC, the corpus built for many same-type events, they reach only about 65-75 B3 precision and about 64-70 CoNLL F1. The corpora designed around "many shootings / many matches" (GVC, FCC) are where systems lose precision. Even the best published systems leave roughly 1 in 8 cluster-mates wrong at the mention level, before any strict cluster-level counting.

### Cited Findings
- **Corpus design.** ECB+ has 43 topics and 982 docs; each topic has 2 subtopics, i.e. two similar event instances, such as two earthquakes. GVC has 1 topic, 241 subtopics, 510 docs, 7,298 event mentions and 1,411 clusters. FCC has 1 topic, 183 subtopics, 451 docs and 2,374 mentions (3,563 in the token-level re-annotation FCC-T). GVC was "specifically intended to create a corpus with ambiguous event mentions", "with many similar event mentions" — [Bugert, Reimers & Gurevych 2021, Computational Linguistics 47(3)](https://ar5iv.labs.arxiv.org/html/2011.12249)
- **Error sources.** In Bugert et al.'s error analysis, "unrelated but similar action mentions caused false positive cases" on ECB+ and GVC. On FCC, systems failed to link "the tournament" / "this year's cup" / "2018 World Cup". Models trained on one corpus "do not perform well on other unseen corpora". Several systems "overfit on the structure of the ECB+ corpus" — [Bugert et al. 2021](https://ar5iv.labs.arxiv.org/html/2011.12249)
- **Bugert et al. in-dataset results** (gold mentions, cross-document evaluation, Table 5/8; CoNLL F1, with LEA P/R in parentheses):

  | Corpus | System | CoNLL F1 | LEA P / R |
  |---|---|---|---|
  | ECB+ | feature-based | 74.8 | 67.9 / 55.1 |
  | ECB+ | Barhom et al. 2019 neural (BA2019) | 79.2 | 67.2 / 68.0 |
  | GVC | feature-based | 59.4 | 56.5 / 38.2 |
  | GVC | BA2019, gold preclustering | 79.8 | 69.5 / 80.9 |
  | FCC-T | feature-based | 54.3 | 30.4 / 60.4 |
  | FCC-T | BA2019 | 48.1 | 39.9 / 27.2 |

  The lemma baseline gives GVC only 33.8 CoNLL F1 — [Bugert et al. 2021](https://ar5iv.labs.arxiv.org/html/2011.12249)
- **Comparison table from Ding et al. 2024** (gold mentions; B3 P / B3 R / CoNLL F1):

  | Corpus | System | B3 P | B3 R | CoNLL F1 |
  |---|---|---|---|---|
  | ECB+ | Caciularu et al. 2021 (CDLM) | 87.9 | 84.9 | 85.6 |
  | ECB+ | Held et al. 2021 | 87.7 | 85.6 | 85.7 |
  | ECB+ | LLM-RCDA (Ding et al.) | 88.4 | 85.7 | 86.0 |
  | GVC | Held et al. 2021 | 83.8 | 82.2 | 83.7 |
  | GVC | LLM-RCDA | 86.8 | 84.8 | 84.4 |
  | FCC | Held et al. 2021 | 65.4 | 61.6 | 64.4 |
  | FCC | LLM-RCDA | 74.7 | 66.8 | 70.3 |

  FCC CEAF-e precision is only 46.7 for the best system. The authors attribute FCC/GVC difficulty to "a considerable number of challenging negatives (i.e., non-coreferential event-mention pairs with very similar contexts)" — [Ding et al. 2024, arXiv 2404.01921](https://arxiv.org/pdf/2404.01921)
- **Rationale distillation, B3 F1.** Nath/Ahmed et al. 2024 (LLM-generated rationales distilled into a student model) reach B3 F1 86.8 on ECB+ and 84.3 on GVC (SOTA claims at the time). They describe GVC as having "similar lexicon across event mentions [that] leads to a high referential ambiguity" — [Ahmed/Nath et al. 2024, "Okay, Let's Do This!", arXiv 2404.03196](https://arxiv.org/pdf/2404.03196)
- **WEC-Eng.** Eirew et al. 2021 report 80.8 CoNLL F1 on ECB+ (then SOTA) and a +9.2 CoNLL F1 gain over the head-lemma baseline on WEC-Eng. A 2026 unified re-analysis lists 61.10 (ECB+) and 83.02 (WEC-Eng) CoNLL F1 under its own setup, not comparable to the originals — [Eirew et al., WEC, arXiv 2104.05022](https://arxiv.org/pdf/2104.05022); [Zhukova et al. 2026, arXiv 2603.00621](https://arxiv.org/html/2603.00621v2)
- **Unverified venue.** A multimodal CDEC paper reports 88.1 / 72.2 CoNLL F1 on ECB+ / WEC-Eng; venue and year not verified (SSRN preprint) — [Qiao et al., SSRN](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=7284343)

### Inferences
- The GVC/FCC "same type, different instance" setting is the closest public analogue to the project's "two KPK cases / two price days" problem. There, the best mention-level precision is about 87 (GVC) and about 75 (FCC) B3. A cluster-level "all members correct" rate would be lower than B3 precision for any cluster with more than 2 members.
- All of these numbers use **gold mentions** with clean, annotated boundaries. Real pipelines on predicted mentions/articles score lower.
- MUC precision runs high (88-92), but MUC rewards over-merging and says little about purity.

### Gaps
- No CDEC paper reports cluster-level purity, i.e. the share of predicted clusters with zero wrong members.
- MEANTIME CDEC system numbers were not retrieved.
- The exact WEC-Eng CoNLL F1 from the original paper was not in retrieved text.
- No high-precision operating-point curve (precision at a fixed low recall) for CDEC was found. Papers report only F1-optimal points.

## Q2. Inter-annotator agreement on event coreference and "same event" news similarity

### Takeaway
Trained humans reach "substantial" but far from perfect agreement on event coreference:
- κ ≈ 0.68-0.76 on ECB+/GVC;
- α = 0.80 on FCC-T action mentions;
- Fleiss κ = 0.49 on fine-grained pair relations.

Measured against adjudicated gold, a trained annotator's pairwise "Identity" precision is only about 87%. In SemEval-2022 Task 8, "same news story" agreement is α = 0.77. No corpus suggests humans would independently agree on about 96% of multi-article clusters under a strict same-occurrence definition.

### Cited Findings
- **ECB+.** Two coders on topics 1-4 (490 cross-document coreference IDs) reached Cohen's κ = 0.76 on cross-document coreference assignment. Mention tagging reached κ = 0.74 (30 tags) and 0.79 (5 main tags), dropping to 0.63 / 0.68 when only tokens tagged by at least one coder are counted — [Cybulska & Vossen 2014, LREC](http://www.lrec-conf.org/proceedings/lrec2014/pdf/840_Paper.pdf)
- **GVC.** On 25 docs, the two annotators produced 432 and 457 event mentions and gave the same annotation in 350 cases, Cohen's κ = 0.72. The paper cites ECB+ at κ 0.68 "for a similar size and agreement analysis" — [Vossen et al. 2018, LREC](https://aclanthology.org/L18-1480.pdf)
- **FCC-T.** Krippendorff's αU = 0.80 for action mentions, 0.67 for participant/time/location spans and 0.57 including subtype. No coreference-link agreement is reported for ECB+ or GVC in that paper — [Bugert et al. 2021](https://ar5iv.labs.arxiv.org/html/2011.12249)
- **Zhao, Xue & Min 2023 (CoNLL): setup.**
  - Task: 2,000 CDLM-preselected event-sentence pairs, 10 news topics, 9-way relation (Identity, Set-Member, Subevent, Concept-Instance, Not-Related, Cannot-Decide, ...).
  - Four trained annotators: Fleiss κ = 48.79 ("moderate"), WAWA 74.40, accuracy vs adjudicated gold 69.85%.
  - No majority among three for 19% of pairs (trained annotators) and 31.45% (Turkers).
- **Zhao et al. 2023: Identity class vs gold.** Trained annotators reach precision 86.90, recall 82.94, F1 84.88. Per-topic annotator accuracy ranges from 53.0 (Blizzcon protests) to 82.0 (Bronx Zoo tiger). Ambiguous recurring triggers ("protest" across several distinct protests) drive the low end — [Zhao, Xue & Min 2023, CoNLL](https://aclanthology.org/2023.conll-1.38.pdf)
- **Zhao et al. 2023: guideline choice.** The guidelines deliberately told annotators to *disregard tense, aspect and modality* ("said he would shake hands" corefers with "shook hands") "in order to achieve better agreement". In other words, agreement was bought by loosening the definition — [Zhao et al. 2023](https://aclanthology.org/2023.conll-1.38.pdf)
- **X-AMR.** Two annotators' symbolic graphs give CoNLL F1 of at best 79.8 (A1) on the ECB+ dev set. The authors call ~80 CoNLL "an upper bound for a purely symbolic approach". The best human precision setting reaches 92.8-100 average P (MUC/B3) at 68.8-80.8 recall — [Ahmed et al. 2024, LREC-COLING, arXiv 2404.08656](https://arxiv.org/pdf/2404.08656)
- **SemEval-2022 Task 8: setup.** OVERALL question: "are the two articles covering the same substantive news story?". 4-point Likert, ~10k pairs, 18 language combinations, 25 trained annotators from 3 institutions, usually 1-3 annotators per pair after codebook + 30 practice + 30 calibration pairs.
- **SemEval-2022 Task 8: agreement.**
  - Krippendorff's α: OVERALL 0.77, GEO 0.73, ENT 0.69, TIME 0.57, NAR 0.69, STYLE 0.46, TONE 0.38.
  - Gwet AC1: OVERALL 0.76.
  - Per-annotator Pearson vs mean of others: 0.85-0.88 for the top 5 annotators, 0.73-0.80 for the bottom 5 (range 0.77-0.88 across the 15 annotators with at least 100 labels).
  - Best system: 0.818 Pearson; the authors state that humans can reach higher correlations.
- **SemEval-2022 Task 8: example.** A COVID-in-India pair sharing GEO/ENT/TIME was labelled "Somewhat Dissimilar" overall because the articles "still refer to different events" — [Chen et al. 2022, SemEval](https://aclanthology.org/2022.semeval-1.155.pdf)

### Inferences
- Human agreement on "same event" is consistently in the κ/α 0.5-0.8 band. That band corresponds to roughly 10-20% of pairwise decisions in dispute when classes are balanced.
- A strict definition is the type that lowers agreement. Annotators struggle most with tense/modality, sets vs members, sub-events, and recurring same-type events, and the project's definition makes "different decision / statement / number / date" count as mixed.
- Expected trained-human cluster purity is not published. As a rough guide: a trained annotator's 87% Identity precision against gold, applied to a 4-6 article cluster, would make independently judged "all members same occurrence" agreement on most non-trivial clusters well under 96%. This is an inference, not a measured number.

### Gaps
- No published human-human agreement for cluster-level "every article reports the same occurrence" judgments, nor for ECB+ inter-annotator CoNLL F1.
- SemEval-2022 does not report how often two annotators disagree on the binary "same story vs not" split (only α/AC1 on the 4-point scale).

## Q3. LLM performance and agreement on pairwise "same event?" judgments

### Takeaway
Zero-shot LLMs are measurably worse than fine-tuned CDEC systems and systematically over-merge. In Zhao et al. 2023, GPT-4's pairwise "Identity" precision was 69% at 91% recall, and GPT-4 never chose "cannot decide". On the harder GVC corpus, zero-shot GPT-3.5 and Llama-2 fall to about 50 B3 F1. Direct published evidence on how often two *different* LLMs disagree on same-event pairs was not found. General LLM-as-judge work shows the best judges below human-human agreement even on easy tasks.

### Cited Findings
- **Zhao et al. 2023 (GPT-4 vs annotators).** Zero-shot GPT-4 accuracy is 64.00%, against 69.85% for trained annotators and 42.65% for Turkers. On "Identity", GPT-4 has precision 69.17, recall 90.74 and F1 78.50, against 86.90 / 82.94 / 84.88 for trained annotators. "GPT-4 did not label a single instance as 'Cannot-Decide'". GPT-4 "tends to label them as 'Identity' too readily" and shows "a strong inclination towards making unsupported inferences". Its example error: a Set-Member relation (two visits) labelled Identity — [Zhao, Xue & Min 2023](https://aclanthology.org/2023.conll-1.38.pdf)
- **Ding et al. 2024 (ECB+, zero-shot, CoNLL F1).** GPT-4 70.0 and Claude-2 56.9, against 76.5 for the head-lemma baseline and 85.7 for the Held et al. 2021 pipeline. In the authors' words, "LLMs are not enough to solve the cross-document ECR problem" — [Ding et al. 2024](https://arxiv.org/pdf/2404.01921)
- **Nath/Ahmed et al. 2024 (zero-shot yes/no pairwise prompts, B3 F1).** GPT-3.5-Turbo scores 79.8 on ECB+ and 49.6 on GVC; LLaMA-2-7B-Chat scores 77.7 and 53.5. A distilled small model reaches 86.8 and 84.3. GVC, the same-type-different-instance corpus, is where the zero-shot LLMs collapse — [arXiv 2404.03196](https://arxiv.org/pdf/2404.03196)
- **X-AMR (GPT-4 graph construction, ECB+ dev subset).** GPT-4 reaches 53.6-68.4 CoNLL F1 against 83.6 for the human annotator, with average precision 83-90.6 against 93-100 for the human — [Ahmed et al. 2024](https://arxiv.org/pdf/2404.08656)
- **Hybrid approaches.** Min et al. 2024 ("Synergetic Event Understanding") report that combining LLMs with small fine-tuned models beats either alone on CDEC. Numbers were not retrieved — [search result pointing to arXiv 2406.02148](https://www.arxiv.org/pdf/2406.02148)
- **General LLM-as-judge agreement** (not event coreference; TriviaQA answer grading). GPT-4 Turbo reaches Cohen's κ 0.84 with humans and Llama-3-70B 0.79, against 0.96 between humans. Smaller judges fall well below, and judges lean lenient — [Thakur et al. 2024/2025, "Judging the Judges"](https://arxiv.org/html/2406.12624v2)

### Inferences
- LLMs are lenient on "same event": high recall, low precision on Identity. That cuts both ways for the project:
  - as a **merge judge**, an LLM is a source of impurity (it over-merges);
  - as a **purity grader**, a strict-AND panel instructed to be strict may instead be miscalibrated toward flagging "mixed". The direction depends on prompt.
- The two judges' errors are not independent. Both are lenient on lexical overlap and both struggle with sets and sub-events, so a strict AND does not behave like two independent draws.
- With the best judge models only at κ ≈ 0.8 with humans on an *easy* QA task, a 4% total error budget (shared between the two judges and the clustering) is tighter than published judge reliability.

### Gaps
- No published study of the disagreement rate between two different LLMs (e.g., GPT-4 vs Claude, or DeepSeek vs GLM) on same-event pairs or cluster purity.
- No 2025-2026 peer-reviewed CDEC benchmark of GPT-4o / Claude 3.x+ / DeepSeek models with precision broken out was found.

## Q4. News story clustering systems: cluster purity/precision at high-precision operating points

### Takeaway
News stream clustering papers report about 94-98% B3 or pairwise precision on the Miranda et al. 2018 / Rupnik corpus. The gold clusters there are coarse "stories": one gold cluster has 1,869 articles on Qatar World Cup / immigrant labour, so these numbers do not measure single-occurrence purity. Where humans judged finer event clusters (EMNLP 2023 key-event discovery), document-to-event mapping precision was only about 62-72%.

### Cited Findings
- **Miranda et al. 2018 (EMNLP, Priberam): data and metric.** Data built from Rupnik et al. 2016's Event-Registry-derived dataset. English test set: 8,726 docs, 222 clusters, about 39 docs per cluster. Metric: pairwise P/R/F1 over document pairs.
- **Miranda et al. 2018: English results.** Best system F1 94.1, P 98.2, R 90.3 (with timestamps). Without timestamps, P 92.9, R 92.5. CluStream baseline: P 98.6, R 65.9.
- **Miranda et al. 2018: other languages.** German best P 99.9, R 94.5. Spanish best P 97.0, R 91.6. Best crosslingual F1 84.0. The timestamp kernel width tuned to σ = 72 h — [Miranda et al. 2018](https://aclanthology.org/D18-1483.pdf)
- **Saravanakumar et al. 2021 (EACL), same English corpus, B3:**

  | System | B3 P | B3 R | B3 F1 | Predicted clusters (gold 222) |
  |---|---|---|---|---|
  | Laban & Hearst 2017 | 94.37 | 85.58 | 89.76 | |
  | Miranda 2018 | 94.27 | 90.25 | 92.36 | 326 |
  | Staykovski et al. 2019 | 95.16 | 93.66 | 94.41 | 484 |
  | Linger & Hajaiej 2020 | 94.19 | 93.55 | 93.86 | |
  | Saravanakumar et al. 2021 | 94.28 | 95.25 | 94.76 | 276 |

  - Removing entity-aware embeddings drops B3 P to 88.30 (S-BERT) / 87.57 (TF-IDF + time).
  - CEAF-e, which weights every cluster equally, is only 76.93 for the best system versus 69.57 for Miranda.
  - On TDT Pilot: B3 P 81.62, R 95.89.
  - "BERT-only models tend to merge topically related but distinct events, such as two different soccer events." Without timestamps, a 1,869-doc Qatar World Cup cluster absorbed unrelated articles.

  — [Saravanakumar et al. 2021](https://ar5iv.arxiv.org/html/2101.11059)
- **Nakshatri et al. 2023 (EMNLP Findings, LLM-assisted key-event discovery).**
  - Automatic "entity purity", the % of docs mentioning at least one top-10 TF-IDF entity, is a lexical proxy rather than same-event purity: LLM method 82.69 at 44.29% coverage, falling to 77.49 at 56.83% coverage. BERTopic 66.00 at 84.04%, HDBSCAN 62.55 at 81.78%.
  - Human evaluation by the authors on a small Climate Change sample:
    - event coherence (top-3 docs agree): 91.07 for the method, 85.48 BERTopic, 84.90 HDBSCAN;
    - pairwise "mapping quality" precision: 72.19 for the method, 69.87 BERTopic, 62.27 HDBSCAN;
    - 5 of 56 events incoherent.
  - This is an explicit coverage-vs-purity trade-off: raising coverage cost about 5 points of purity — [Nakshatri et al. 2023](https://aclanthology.org/2023.findings-emnlp.274.pdf)
- **LLM-enhanced GDELT clustering (2024).** Evaluated by a cluster-stability index (CSAI), not by same-event precision — [arXiv 2406.10552](https://arxiv.org/abs/2406.10552)

### Inferences
- The widely cited "about 95% precision" news-clustering results are pairwise or B3 numbers on story-level gold clusters with timestamps. Pairwise and B3 precision are dominated by large, easy clusters (B3 "favors large clusters", per Saravanakumar et al.). The cluster-equal metric (CEAF-e about 77) is far lower.
- At high-precision operating points, pairwise P of about 98-99 comes with recall of 66-90 (CluStream, Miranda). Even this sits at a coarser granularity than "one decision / one statement / one number".
- Event Registry, Story Forest and similar production systems publish no peer-reviewed purity number under a strict same-occurrence definition. None was found in this search.

### Gaps
- No peer-reviewed cluster-level purity for Event Registry, Story Forest, or 2024-2026 LLM story clustering at single-occurrence granularity.
- Staykovski et al. 2019 results are available only via the Saravanakumar comparison table (B3 P 95.16).

## Q5. Timeline summarization datasets: what a timeline item is, and whether purity is measured

### Takeaway
TLS benchmarks (T17, CRISIS, ENTITIES) define a timeline item as a **date plus 1-3 journalist-written summary sentences**. Evaluation uses only date F1 and alignment-based ROUGE, and clustering-based TLS methods are never scored on cluster purity. TLS gives no precedent for a 96% purity bar.

### Cited Findings
- **Dataset definitions.**
  - T17: 9 topics, 19 timelines, avg 36 dates, 2.9 sentences per date.
  - CRISIS: 4 topics, 22 timelines, 29 dates, 1.3 sentences per date.
  - ENTITIES: 47 topics/timelines, 23 dates, 1.2 sentences per date, about 12-year span. Ground truth comes from CNN Fast Facts ("people" category); articles come from The Guardian API.
  - An entry is dropped if no article is published within ±2 days — [Ghalandari & Ifrim 2020, ACL](https://arxiv.org/pdf/2005.10107)
- **Evaluation.** Metrics are alignment-based ROUGE-1 F1 (AR1-F) and Date-F1 only. The clustering baseline (CLUST: Markov clustering on article TF-IDF with temporal constraints, cluster date = most-mentioned date) is evaluated only through the resulting timeline, e.g. AR1-F 0.051 vs 0.042 on ENTITIES — [Ghalandari & Ifrim 2020](https://arxiv.org/pdf/2005.10107)
- **LLM-era TLS.** A 2026 LLM timeline-summarization preprint (NTS-CoT) groups summaries by LLM pairwise "same event" judgments after vector retrieval. That is structurally the project's pipeline, but it reports no purity number — [arXiv 2606.13171](https://arxiv.org/pdf/2606.13171)

### Inferences
- In TLS, a "timeline item" is a date-level journalist summary, not a cluster whose every member must report the same occurrence. The field's convention tolerates mixed clusters as long as the summary aligns with the reference date.

### Gaps
- The original Timeline17/Crisis papers (Tran et al. 2013/2015) were not re-read here. No TLS paper found measures cluster purity.

## Q6. Bottom line: human ceiling and implications for a 96% strict-AND two-LLM bar

### Takeaway
No published system, human or machine, reports about 96% cluster-level purity under a strict single-occurrence definition. The relevant published ceilings are lower:
- trained-human pairwise Identity precision of about 87% vs gold;
- human κ/α 0.49-0.80;
- best-system B3 precision about 87-88 on ECB+/GVC and about 75 on FCC.

A two-LLM strict-AND grader adds its own false-"mixed" rate on top of true impurity. A measured 96/100 therefore requires true purity of about 99-100% *and* a near-zero judge false-alarm rate. The project's 83-87/100 plateau is in line with, or better than, what the literature implies is attainable.

### Cited Findings
- **Human ceilings.**
  - Trained annotators vs adjudicated gold, pairwise Identity: P 86.90 / R 82.94; trained-annotator Fleiss κ 0.49 — [Zhao et al. 2023](https://aclanthology.org/2023.conll-1.38.pdf)
  - ECB+ coreference κ 0.76 — [Cybulska & Vossen 2014](http://www.lrec-conf.org/proceedings/lrec2014/pdf/840_Paper.pdf)
  - GVC κ 0.72 — [Vossen et al. 2018](https://aclanthology.org/L18-1480.pdf)
  - SemEval-2022 OVERALL α 0.77 — [Chen et al. 2022](https://aclanthology.org/2022.semeval-1.155.pdf)
- **System ceilings.** B3 precision is 88.4 on ECB+, 86.8 on GVC and 74.7 on FCC; FCC CEAF-e precision is 46.7 — [Ding et al. 2024](https://arxiv.org/pdf/2404.01921)
- **News clustering.** B3 precision is about 94-95 on coarse story clusters, but cluster-equal CEAF-e is about 77 — [Saravanakumar et al. 2021](https://ar5iv.arxiv.org/html/2101.11059). Human-judged pairwise mapping precision on finer LLM-discovered events is 72% — [Nakshatri et al. 2023](https://aclanthology.org/2023.findings-emnlp.274.pdf)
- **LLM judges.** They are lenient on Identity (GPT-4 P 69 / R 91) and never abstain — [Zhao et al. 2023](https://aclanthology.org/2023.conll-1.38.pdf). The best LLM judges reach only κ 0.79-0.84 with humans on an easy grading task, against human-human 0.96 — [Thakur et al.](https://arxiv.org/html/2406.12624v2)

### Inferences
These are back-of-envelope figures derived from the cited numbers and the task's own facts, not published results.

- **Bar arithmetic.** With n = 100, Wilson LB >= 0.90 needs at least 96 pure, since 95/100 gives a LB of 0.888.
- **Judge false alarms under strict AND.**
  - Let true purity be p and let each judge flag a truly pure cluster as mixed at rate f. Under strict AND with roughly independent false alarms, measured purity ≈ p·(1−f)², ignoring missed impurities.
  - f = 0.02 gives (1−f)² ≈ 0.960, so a measured 96 needs p ≈ 1.00.
  - f = 0.05 gives (1−f)² ≈ 0.90, so a measured 96 is unreachable even at p = 1.
  - The panel flagged 0-5% of syndicated near-copy anchors as mixed. If those anchors are truly pure, this is a direct estimate of f in that range, and the bar sits at or beyond the measurement floor.
  - With correlated judges, the AND penalty is smaller than (1−f)² but never below (1−f_max).
- **Cluster size compounds errors.** A cluster judgment fails if any member is wrong. With per-member false-merge probability q, a cluster of k merged atoms is pure with probability about (1−q)^(k−1). Even q = 2% gives about 92% purity at k = 5. Literature pairwise precision for humans (87%) and LLMs (69%) implies q far above 2% on hard same-type pairs.
- **Near-copy groups cap purity before any merging.** These groups were rated only 84/100 pure, mostly on daily price-template articles. Two readings:
  - (a) the template articles genuinely report different occurrences (different day, different number) and MinHash wrongly collapses them, a real-impurity cap present before any merging;
  - (b) the judges over-flag.

  Either way, the stage that should be closest to 100% pure is measured at 84. A pipeline built on top of it cannot measure 96 unless that stage is fixed or excluded (e.g., price-template articles routed out as non-moments).
- **The project's standard is stricter than any benchmark's.**
  - It is stricter than ECB+/GVC guidelines, which ignore tense/modality in Zhao et al., and stricter than SemEval's "same substantive news story".
  - It counts a different statement, decision, number or date by the same entity as mixed, much closer to FCC/GVC instance-level identity, where the best systems score B3 P 75-87.
  - No published human-agreement study supports a 96% ceiling at that granularity.
- **Defensible alternatives:**
  1. Calibrate the panel against a small expert-adjudicated set and report purity corrected for judge false-alarm rate.
  2. Set the bar relative to measured judge agreement on known-pure items, e.g. near-copies after removing price templates.
  3. Trade recall for precision explicitly with fewer, smaller merges; the literature shows about 98% pairwise precision only at 66-90% recall, even at story granularity.
  4. Use a majority rule rather than strict AND, if the judge false-alarm rate is non-trivial.

### Gaps
- No published human ceiling exists for strict cluster-level same-occurrence purity. This is the decisive missing number; it would have to be measured in-house, e.g. two independent expert adjudications of the same 100 clusters.
- No published measurement exists of DeepSeek or GLM false-"mixed" rates on known-pure clusters.
- No paper was found that reports precision-recall curves for event clustering at 95%+ cluster-level precision.

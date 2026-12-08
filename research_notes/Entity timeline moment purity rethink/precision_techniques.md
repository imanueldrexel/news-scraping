# Techniques that raise precision (purity) of news event clusters in the "same topic, different occurrence" case

Scope note: the in-house pipeline is MinHash collapse, then e5-large complete-linkage atoms (cut 0.07, 72 h), then top-8 merge proposals (<0.095), then a deepseek-v4-flash pair judge on branch cards, plus regex vetoes. It plateaus at 83-87/100 pure against a bar of 96. Of the 13 remaining failures, 9 are judge-approved merges of related occurrences and 4 are single atoms that mix occurrences ("17 Nov" vs "27 Nov", "60% next year" vs "80% in 2029", two regional chapters). Everything below is aimed at those two failure classes. Benchmark numbers come from English CDEC/TLS corpora, not from Indonesian news; transfer is an inference.

The closest public analogue to this failure case is the GVC corpus (Gun Violence Corpus, many similar shooting incidents). The numbers below show both LLMs and lemma heuristics collapsing there while staying strong on ECB+. That GVC was built around many similar incidents is background knowledge, not checked against a source in this session.

## Q1. Per-article LLM structured event extraction ("YYYY-MM-DD: who did what"): LLM-TLS and similar pipelines, field error rates, whether signatures help as cluster keys or vetoes

### Takeaway
LLM-TLS shows that rewriting each article as one dated event line before clustering is the single biggest lever in its ablation: Date-F1 0.242 vs 0.142 when the headline is used instead. The closest controlled evidence for precision is Min et al. (ACL 2024). An LLM "elaboration" of each mention that adds who, when and where cut same-type/different-argument false positives by 31% (ECB+), 39% (GVC) and 90% (FCC). Signatures work best as an input to the judge and as a conjunctive veto. Used as the clustering key itself, they lose recall: GPT-4-built argument IDs reach 86-91% precision but only 58-68 CoNLL F1.

### Cited Findings
- **LLM-TLS event lines:** LLM-TLS (Hu, Moon & Ng, ACL 2024) turns each article into a one-shot "keyword event summary" in a fixed format, a date plus a short description, e.g. "2002-07-17: Apple CEO Steve Jobs announces the iPod at MacWorld in New York". The format gives temporal anchoring and a clean input for clustering. Code: github.com/nusnlp/LLM-TLS. — [Hu et al. 2024](https://aclanthology.org/2024.acl-long.390.pdf)
- **LLM-TLS clustering:** Event lines are embedded with GTE-large, and the top N=20 neighbours are retrieved. A few-shot LLM (Llama2-13B) answers "same event?" per pair, and each yes adds an edge. A date heuristic keeps only candidates that share the query event's date. Clusters are the resulting graph components. — [Hu et al. 2024](https://aclanthology.org/2024.acl-long.390.pdf)
- **LLM-TLS ablation (ENTITIES), event line vs alternatives:**

  | Input | AR-1 | AR-2 | Date-F1 |
  |---|---|---|---|
  | LLM event line | 0.091 | 0.040 | 0.242 |
  | Headline | 0.038 | 0.009 | 0.142 |
  | First sentence | 0.040 | 0.011 | 0.134 |
  | First 3 sentences | 0.032 | 0.008 | 0.147 |

  Retrieval depth barely matters: N=10/20/50 gives Date-F1 0.235/0.242/0.240. — [Hu et al. 2024](https://aclanthology.org/2024.acl-long.390.pdf)
- **LLM-TLS same-event prompt is loose.** It says to treat two events as the same "if the two events occur on the same date or within a short time span, and they are about the same topic related to the keyword". This rule licenses exactly the related-occurrence merges that this pipeline is failing on. Its few-shot examples do include two "No" cases for same-person, adjacent-day, different acts: Clinton's law-licence deal vs his pardons a day later, and Woods tying a record vs breaking it a month later. — [Hu et al. 2024, App. A.2.2](https://aclanthology.org/2024.acl-long.390.pdf)
- **LLM-TLS clustering scores and hallucination rate:**
  - Event-TLS clustering (tweets, CrisisLTLSum, fine-tuned Llama2-13B membership classifier): precision 89.63 / recall 79.74 / F1 81.94 in retrieval mode, and 87.27 / 82.10 / 82.54 in global mode.
  - GPT-4 prompted to cluster tweets directly: F1 56.65 ± 16.08 over 5 trials, vs 87.26 ± 4.95 for the pairwise pipeline.
  - Field error rate: 4.8% of 1,000 Llama2-13B event summaries had factual inconsistencies (GPT-4 screen plus manual check). — [Hu et al. 2024](https://aclanthology.org/2024.acl-long.390.pdf)
- **LLM-TLS cost:** It ran on GPU (A100, vLLM). Topic runs took 2-36 GPU-hours with Llama2-13B. No API cost is given. — [Hu et al. 2024, Table 8](https://aclanthology.org/2024.acl-long.390.pdf)
- **Min et al. (ACL 2024), "Synergetic Event Understanding":**
  - Method: an LLM first "elaborates" each event mention from its article, then expands its entities and adds "available or approximate dates, inferred from the publication date if needed". A small fine-tuned model makes the coreference call.
  - CoNLL F1, collaborative vs small model alone vs GPT-4 few-shot alone:

    | Corpus | Collaborative | Small model | GPT-4 few-shot |
    |---|---|---|---|
    | ECB+ | 86.7 | 85.2 | 76.8 |
    | GVC | 87.4 | 84.7 | 10.2 |
    | FCC | 78.7 | 71.7 | 6.1 |

    The GVC/FCC GPT-4 scores are attributed mainly to input truncation. — [Min et al. 2024](https://arxiv.org/html/2406.02148v1)
- **Min et al. error split:** False positives are split into FPA (same event type, differing arguments) and FPT (different type).
  - FPA fell 1,775→1,227 on ECB+, 1,412→865 on GVC and 38,522→4,037 on FCC.
  - FN rose on GVC (1,041→1,173).
  - The authors conclude that the argument details (who/when/where) matter most for separating similar events.
  - Cost on the ECB+ test set: about 658k input and 213k output tokens over 400+ calls, vs 166k/25k and 10 calls for direct prompting. — [Min et al. 2024](https://arxiv.org/html/2406.02148v1)
- **X-AMR (Ahmed et al., LREC-COLING 2024): structured signatures as keys.**
  - Method: each mention gets an event ID from ARG-0 + PropBank roleset + ARG-1, optionally with location and time. Mentions whose IDs intersect are coreferent, which makes clustering linear.
  - With human-annotated arguments: up to 79.8 CoNLL F1 on the ECB+ dev set (lemma baseline 63.7) and precision up to 92.8%.
  - With GPT-4-generated arguments: best 58.0 F1 with document context and 68.4 with corpus-level event descriptions, at 86.1-90.6% precision.
  - GPT-4 errors: it found only 5 of 26 nested-event arguments, could not resolve relative times and places, and gave inconsistent name variants for one place. — [Ahmed et al. 2024](https://arxiv.org/html/2404.08656v1)
- **Zero-shot argument extraction is weak against fine-tuned models.** Fine-tuned Flan-T5 beats zero-shot GPT-3.5/GPT-4 on event argument extraction, with GPT-4 around 35 F1 on a WikiEvents row (search snippet, not fully read). — [Small Models Are (Still) Effective, 2024](https://arxiv.org/html/2404.08579v1)
- **Strict span matching underestimates LLM extraction.** Exact-match scoring "significantly underestimates" LLM event extraction, so published field-level F1 overstates the error for a use where only a normalized value matters (a date, a number, an actor). — [Beyond Exact Match, 2024](https://arxiv.org/html/2410.09418v1)

### Inferences
- **Field reliability, from the evidence above:**
  - Exact argument spans: 35-60 F1.
  - Whole-summary faithfulness: about 95%.
  - Relative times and places are the weakest fields.
  - So a veto should fire only on two explicitly stated, normalized, conflicting values (two different ISO dates, two different numbers for the same quantity, two different named actors or branches). It should never fire on a field that is missing.
- **Veto, not cluster key.** X-AMR shows conjunctive signature matching is high-precision but loses recall. Min shows that adding arguments to the decider's input removes most argument-conflict false positives. The design that fits is: (a) per-article event line plus slots fed into the judge card, (b) a hard veto on explicit slot conflict, (c) embeddings and the judge keep doing recall.
- **Cost.** About 2,000 articles/day × roughly 700 input + 80 output tokens is about 1.4M input and 0.16M output tokens/day. Per project memory, the knowledge extractor already makes one DeepSeek call per article (persons/orgs/locations/event_type). Adding event_date, action, object, key_number+unit, place and branch to that same JSON schema is close to zero marginal calls. Exact $/token for deepseek-v4-flash was not looked up.
- **What this targets in the 13 failures:**
  - It goes straight at the 4 within-atom failures, which embeddings cannot see: dates 17 vs 27 Nov, 60% vs 80% with different target years, different regional branch actors. Those need a split of the atom by signature conflict, not a judge.
  - It also gives the judge explicit facts for the 9 related-occurrence merges.

### Gaps
- No public paper measured extraction-field error rates on Indonesian news, or a flash-class model on dates and numbers specifically.
- No paper found ablates "signature conflict as veto" alone on cluster purity. Min's FPA reduction is the nearest proxy.
- LLM-TLS reports no per-cluster purity for topic TLS, only ROUGE and Date-F1.

## Q2. Argument/slot-level matching in cross-document event coreference (Barhom 2019, Held 2021, CDLM, Ahmed 2023, Nath 2024, LLM CDEC): does slot-conflict detection cut false merges?

### Takeaway
Across the CDEC literature, the dominant false-positive class is same trigger/topic with different participants, time or place. Argument-aware models and argument-enriched inputs reduce it. Zero-shot LLMs as pair deciders are clearly worse than fine-tuned small models on the hard corpus (GVC 49.6-53.5 B³ vs 84.3). GPT-4 is documented as overconfident and as forcing decisions when evidence is insufficient, which matches the in-house "judge approves related occurrence" failure.

### Cited Findings
- **Ahmed et al. 2023 ("2*n is better than n²"): lemma heuristic.**
  - A pair passes if trigger lemmas match or are synonyms, then sentence-lemma overlap above a tuned threshold decides.
  - Lemma-only CoNLL F1: 76.4 on ECB+ but 51.8 on GVC.
  - Pruned cross-encoder: 81.7 on ECB+ and 75.0 on GVC. Held et al. 2021 got 85.7 and 83.7. The heuristic discards about half the GVC negatives.
  - Coreferent pairs are about 5-10% of all pairs. Code: github.com/ahmeshaf/lemma_ce_coref. — [Ahmed et al. 2023](https://arxiv.org/html/2305.05672v1)
- **Ahmed et al. 2023 hard-pair analysis.** Same-lemma false positives come from:
  - different participants or nationalities ("British climber dies" vs "Australian ski mountaineer dies");
  - "different events with similar context and different times" (gunshots on different days);
  - set-member relations (plural "homicides" vs one homicide);
  - weak temporal reasoning ("Saturday", "New Year's Day").

  This maps one-to-one onto the in-house failures: regional chapters are different participants, 17 vs 27 Nov is different times, and an aggregate count vs one incident is set-member. — [Ahmed et al. 2023](https://arxiv.org/html/2305.05672v1)
- **Nath et al. 2024 (NAACL), "Okay, Let's Do This!": LLM rationales distilled into a small model.**
  - Llama-2-7B-Chat writes free-text rationales grounded in participants, times, entities and locations. A Longformer-base pair scorer is trained with them.
  - B³ F1: 86.8 ECB+, 84.3 GVC, 64.5 AIDA Phase 1.
  - Zero-shot LLM pair deciders scored far lower: Llama-2-7B 77.7 / 53.5 / 47.8 and GPT-3.5-Turbo 79.8 / 49.6 / 56.0.
  - The rationales can hallucinate, e.g. claiming a fact is in both documents when it is in one. — [Nath et al. 2024](https://arxiv.org/html/2404.03196v1)
- **Nath et al. 2024 qualitative wins** come from argument and location differences: different victims and neighbourhoods in Baltimore, and a GVC pair with different victim counts (5 vs 1+4). — [Nath et al. 2024](https://arxiv.org/html/2404.03196v1)
- **Zhao, Xue & Min (CoNLL 2023): GPT-4 as a CDEC annotator.** Zero-shot GPT-4 clearly beat crowd workers and matched trained annotators. It "tends to be overconfident" and "forces annotation decisions when the available information doesn't justify them". — [Zhao et al. 2023](https://aclanthology.org/2023.conll-1.38/)
- **Rationale-centric counterfactual augmentation (2024).** Pretrained-LM ECR systems show "excessive reliance on" trigger-lexical matching. The method intervenes on triggers and context with an LLM in the loop to weaken that shortcut, and reports state of the art on three CDEC benchmarks. A search snippet said GPT-4 scores about 70 CoNLL F1 on ECB+ and the system beats it by 16 points; that was not verified on the page. — [arXiv 2404.01921](https://arxiv.org/abs/2404.01921)
- **Held, Iter & Jurafsky 2021 ("Focus on what matters").** It learns an embedding space where mentions cluster around gold centroids, samples hard negatives only from those neighbourhoods, and scores pairs with a fine-grained discourse-feature classifier. It reports state of the art on ECB+, GVC, FCC and CD2CR (ECB+ 85.7 / GVC 83.7 CoNLL, as quoted by Ahmed et al.). — [Held et al. 2021](https://aclanthology.org/2021.emnlp-main.106/); numbers via [Ahmed et al. 2023](https://arxiv.org/html/2305.05672v1)

### Inferences
- The in-house judge is a zero-shot flash LLM pair decider, the class that scores 49-56 B³ on GVC-like data. The 9 judge-approved related-occurrence merges are the expected failure, not a prompt bug. That fits the finding that a stricter rubric gave no gain.
- The literature levers that help are (a) argument-explicit inputs (Min, Nath) and (b) training a small decider on hard negatives drawn from the same neighbourhood (Held, Ahmed). Lever (b) needs labelled pairs and a GPU for fine-tuning, and is covered under Q4.
- **Slot-conflict detection.** No CDEC paper tested a pure rule "veto if a slot conflicts". The FPA reductions (Min) and the hard-pair taxonomy (Ahmed) are strong indirect evidence that it targets the right errors. The in-house regex vetoes already do this for surface numbers and dates. An LLM-normalized slot layer extends it to actors and branches, and to relative dates resolved against the publication date.
- **Barhom 2019 and CDLM.** Barhom et al. 2019 (joint entity-event, argument-aware) and Caciularu et al. CDLM were not fetched. Both need GPU training and are not CPU-fit as training pipelines.

### Gaps
- No precision-only numbers (as opposed to F1) were found for LLM pair deciders on GVC.
- No 2025-2026 GPT-4o/DeepSeek CDEC evaluation was found in the searches run.
- Barhom 2019 and CDLM numbers were not retrieved.

## Q3. Seed/star clustering with per-member verification, cluster cleaning and outlier eviction, LLM cluster verification ("does every article report X?") vs pairwise checks

### Takeaway
The evidence argues against relying on post-hoc LLM cluster correction alone. In Viswanathan et al., an LLM asked to re-check low-confidence assignments "rarely disagrees" with the cluster, and when it does it is frequently wrong: 55-57% accurate on two datasets. Verification works better when it checks a member's explicit facts against a cluster-level statement (a label or signature) than when it asks an open "does this belong?" question. Little quantitative work exists on summary-grounded per-member verification for news events.

### Cited Findings
- **Viswanathan et al. (TACL 2024), three ways to add an LLM to clustering.** Gains over K-Means:

  | Method | Result |
  |---|---|
  | Keyphrase expansion before clustering | Best on 3 of 5 datasets (e.g. Tweet +4.5 Acc, OPIEC59k +3.3 avg) |
  | LLM pairwise pseudo-oracle (PCKMeans) | Mixed: Tweet +7.8 Acc, Bank77 −4.4 Acc, ReVerb45k −0.2 avg |
  | Post-correction of low-confidence points | About 0 (Tweet +1.5, others ±0.4) |

  — [Viswanathan et al. 2023/2024](https://arxiv.org/html/2307.00524v1)
- **Viswanathan et al., oracle accuracy and cost.**
  - Pseudo-oracle accuracy on the 500 lowest-confidence points: 86.7% OPIEC59k, 95.0% CLINC, 96.8% Tweet.
  - Post-correction reassignments were 55.0% / 57.0% / 89.7% accurate. The LLM is "disproportionately inaccurate" on points the clusterer was unsure about.
  - Cost (GPT-3.5, June 2023): PCKMeans $10-42 per dataset for 20k pairs; keyphrase expansion $1-11. — [Viswanathan et al.](https://arxiv.org/html/2307.00524v1)
- **LLMEdgeRefine (EMNLP 2024)** runs K-means, then has the LLM reassess and reassign "edge points". This targets boundary members rather than every member. Numbers not retrieved. — [LLMEdgeRefine](https://preview.aclanthology.org/credits/2024.emnlp-main.1025)
- **Reasoning-Based Refinement of Unsupervised Text Clusters (Findings ACL 2026).** Its stages are coherence verification (is the cluster summary supported by its members?), redundancy adjudication (merge or reject) and label grounding. The abstract reports "consistent improvements" with no numbers, and it was evaluated on social-media corpora, not news events. — [arXiv 2604.07562](https://arxiv.org/abs/2604.07562)
- **D2CS (Findings EMNLP 2025)** iteratively refines clusters with LLM-generated summaries and contrastive document-pair evaluations. Snippet only. — [D2CS](https://preview.aclanthology.org/ingest-ijcnlp-aacl/2025.findings-emnlp.1283.pdf)
- **LLM-TLS's incremental assignment is star-like on input but single-link on output.** A new item is compared with its retrieved neighbours, each yes adds an edge, and the item joins the timeline with the nearest-in-time tweet. — [Hu et al. 2024](https://aclanthology.org/2024.acl-long.390.pdf)
- **Whole-set clustering by an LLM is unreliable.** GPT-4 asked to cluster a set of items in one prompt scored F1 56.65 with SD 16.08 across 5 trials. — [Hu et al. 2024](https://aclanthology.org/2024.acl-long.390.pdf)

### Inferences
- **Star vs agglomerative.** No benchmark compares seed (star) clustering with verification against agglomerative merging for event purity. Structurally, star clustering bounds drift: every member is checked against one seed, so A~B~C chains cannot form. That is what the worst-pair edge check approximated, at a 40% refusal cost.
- **A cheaper form of the same guarantee.** Give each moment a canonical event signature (date, actor, action, object, number), taken from the medoid's extraction. Admit a member only when its own extracted signature does not conflict on any explicitly stated slot. This is a code check, with no extra LLM call per pair.
- **Use the LLM narrowly.** Viswanathan's post-correction result says an open "does this belong?" question is weak: the LLM agrees with the existing cluster. If an LLM verify step is used, it should be fact-anchored. For example: "The moment is: 2026-11-17, KPU opens registration. Does article X report this same registration opening on this date? Quote the date it states." That shape resembles CoVe's independent verification questions (Q6).
- **"Verify then show".** Publish a moment only after every member passes the signature check. Members that fail go back out as singletons or into a new moment. On a precision-first bar this trades recall for purity, which is the direction the 96/100 bar requires.

### Gaps
- No paper found reports purity gains from per-member verification against a cluster label for news events.
- Numbers for LLMEdgeRefine, D2CS and arXiv 2604.07562 were not retrieved: abstracts and snippets only.

## Q4. Cross-encoder rerankers for "same event" (SemEval-2022 Task 8, multilingual) as a cheaper or stronger pair decider than a flash LLM

### Takeaway
SemEval-2022 Task 8 cross-encoders reach about 0.82 Pearson on graded news-pair similarity. That task is graded similarity across several dimensions, not a binary "same occurrence" decision, so no evidence was found that an off-the-shelf model separates related occurrences. The stronger CDEC evidence is that a small fine-tuned pair model trained on in-domain hard negatives beats zero-shot LLMs by wide margins on GVC-type data. Training is GPU-bound; inference on CPU is feasible at this volume.

### Cited Findings
- **SemEval-2022 Task 8 setup.** About 10,000 news article pairs across 18 language combinations, annotated on seven similarity dimensions; 4,918 training pairs. The best systems reached about 0.818 correlation with gold labels. — [Chen et al. 2022](https://aclanthology.org/2022.semeval-1.155/)
- **HFL (1st place).** XLM-R with the article pair encoded jointly (a cross-encoder, regressing on [CLS]), plus data augmentation, multi-label loss, R-Drop and head-tail truncation. Pearson 0.818. — [HFL 2022](https://arxiv.org/pdf/2204.04844)
- **GateNLP-UShef (2nd place).** A Siamese (bi-encoder) transformer plus entity features, not a cross-encoder. — [GateNLP-UShef 2022](https://arxiv.org/pdf/2205.15812)
- **EMBEDDIA.** It found sentence-representation semantic similarity the strongest approach, placing 5th cross-lingual and 2nd English. Snippet only. — [SemEval-2022 Task 8 proceedings](https://aclanthology.org/2022.semeval-1.155/)
- **Small fine-tuned models beat zero-shot LLMs on hard CDEC.** A fine-tuned small pair scorer reached 84.3 B³ on GVC against GPT-3.5's 49.6 zero-shot (Nath 2024); RoBERTa reached 84.7 CoNLL against GPT-4 few-shot's 10.2 (Min 2024). — [Nath et al. 2024](https://arxiv.org/html/2404.03196v1); [Min et al. 2024](https://arxiv.org/html/2406.02148v1)

### Inferences
- **Options for a cross-encoder here:**
  - An off-the-shelf SemEval-trained XLM-R scorer is a plausible cheap recall-side scorer.
  - It is unlikely to fix related-occurrence merges, because those pairs score as highly similar on entities, geography and narrative.
  - The useful version is distillation: label about 2-5k in-house hard pairs (same entity, within 0.095, judged by an LLM panel plus slot conflicts) and fine-tune a multilingual cross-encoder. This mirrors Nath's rationale distillation.
- **Compute.** Fine-tuning needs a GPU: GPU-only for training, unless a small model is trained slowly on CPU. Inference on CPU for about 2,000 articles × 8 proposals = 16k pairs/day with XLM-R-base at 512 tokens is feasible in minutes to an hour, which is an inference, not benchmarked.
- **Indonesian coverage.** It is unverified whether Indonesian is among the 18 SemEval language combinations. Recollection is that it is not, so an off-the-shelf model would be zero-shot for Indonesian.

### Gaps
- No published precision for a cross-encoder on a binary "same occurrence vs related occurrence" news task.
- No multilingual "same event" cross-encoder checkpoint with Indonesian evaluation was found.
- CPU latency for XLM-R cross-encoders at 16k pairs/day was not measured.

## Q5. Temporal constraints: tighter windows, event-date (not publication-date) anchoring, splitting moments by stated event date

### Takeaway
Published LLM clustering pipelines use hard temporal gates: same stated date for candidate events in LLM-TLS topic TLS, and 24 h for tweets. Wrong event times are a named source of same-lemma false positives in CDEC. Indonesian has no hand-crafted HeidelTime resources, so the event-date normalization should come from the LLM extraction call, resolved against the publication date as Min et al. do. Splitting a moment by explicitly stated, conflicting event dates is the most direct fix for the "17 Nov vs 27 Nov" class.

### Cited Findings
- **LLM-TLS temporal gates.** For topic TLS a date heuristic "filters candidates to ensure they share the same date with the query event" (the date in the generated event line, not the publication date). Event TLS confines retrieval to a 24-hour window. — [Hu et al. 2024](https://aclanthology.org/2024.acl-long.390.pdf)
- **Min et al. step-2 prompt** asks the LLM for "available or approximate dates, inferred from the publication date if needed". The paper's examples mainly add dates and locations, and the FPA reductions followed (Q1). — [Min et al. 2024](https://arxiv.org/html/2406.02148v1)
- **Time-related false positives in CDEC.** "Different events with similar context and different times" and weak temporal reasoning ("Saturday", "New Year's Day") are named classes. — [Ahmed et al. 2023](https://arxiv.org/html/2305.05672v1)
- **GPT-4 and relative time.** It could not resolve relative times and locations in X-AMR argument generation. — [Ahmed et al. 2024](https://arxiv.org/html/2404.08656v1)
- **HeidelTime and Indonesian.** HeidelTime has hand-crafted resources for 13 languages and automatically generated resources for 200+. The automatic ones are lower quality, and their quality "differs significantly between languages". No Indonesian-specific evaluation was found. — [HeidelTime temporal tagging page](https://ds.ifi.uni-heidelberg.de/resources/temporal-tagging/); [Strötgen & Gertz, EMNLP 2015](https://www.cs.cmu.edu/~ark/EMNLP-2015/proceedings/EMNLP/pdf/EMNLP063.pdf)

### Inferences
- **Event-date anchoring.** Store event_date (ISO), date_kind (occurred / scheduled / deadline / target-year) and date_explicit (bool) per article from the LLM call. Split or veto when two explicit dates of the same kind differ.
  - Same-kind matters: "60% next year" vs "80% in 2029" are target years for two different policy statements, so two explicit target years that differ are a split signal.
  - Publication-date windows (72 h) stay as the recall gate.
- **Narrowing the window alone is unlikely to help.** The failing pairs are mostly within days, and "registration opens 17 Nov" vs "27 Nov" can be published on the same day. The lever is the stated date, not the window. That agrees with the in-house finding that atom cut sweeps were not the lever.

### Gaps
- No public measurement of LLM relative-date normalization accuracy on Indonesian ("Senin depan", "pekan lalu").
- No ablation found isolating event-date splitting on purity.

## Q6. Self-consistency / multi-sample judging, asking for "different" evidence, chain-of-verification, cross-family judges (and same-model grading risk)

### Takeaway
Multi-sample voting gives sizeable gains on reasoning tasks (5-17 points for CoT self-consistency) but small ones elsewhere (0-2 points at k=3 for agents). Sample agreement is a better uncertainty signal than an aggregator, so the cheapest use is "refuse the merge unless k of k samples agree". Panels of diverse model families beat a single large judge and reduce self-preference bias, at lower cost. Chain-of-Verification (independent verification questions) more than doubled list precision in its paper (secondary-source figures). There is a concrete risk if the merge judge and the purity grader share a model family.

### Cited Findings
- **Self-consistency gains vary by task.** Majority vote over sampled reasoning paths improved CoT accuracy 5-17 points on single-turn tasks (Wang et al. 2023), but only 0-2 points for k=3 agent runs. Self-consistency is "a conditional proxy for correctness, not a standalone confidence score", and verbalized confidence is typically overconfident. These are search-result summaries of several 2023-2026 papers, not read in full. — [Systematic Evaluation of Uncertainty Estimation, 2025](https://arxiv.org/html/2510.20460v1); [When Agents Disagree With Themselves, 2026](https://arxiv.org/pdf/2602.11619)
- **Panel of LLM evaluators (PoLL, Verga et al. 2024).** Three smaller judges from different families (Command R, Claude 3 Haiku, GPT-3.5) beat a single large judge across 3 settings and 6 datasets. The panel showed less intra-model bias and cost more than 7x less; it had the highest Cohen's κ with humans in its Figure 1. Evaluators tend to prefer their own family's outputs. — [Verga et al. 2024](https://arxiv.org/abs/2404.18796v2)
- **Chain-of-Verification (Dhuliawala et al., Findings ACL 2024).** The steps are: draft, plan verification questions, answer them independently of the draft, revise. Reported via a secondary summary, not verified on the paper: Wikidata list precision 0.17 → 0.36 (Llama-65B) and MultiSpanQA F1 0.39 → 0.48. — [Dhuliawala et al. 2024](https://aclanthology.org/2024.findings-acl.212); figures via [papers.lunadong.com](https://papers.lunadong.com/paper/4495)
- **GPT-4 overconfidence on CDEC** (cited under Q2): it is overconfident and forces decisions on insufficient information. — [Zhao et al. 2023](https://aclanthology.org/2023.conll-1.38/)

### Inferences
- **"Ask for different evidence."** CoVe's mechanism suggests replacing "are these the same event?" with independent factual questions, one per branch, each answered without seeing the other branch: "What date did this happen? Who acted? What number?" Code then compares the answers. This is structurally the per-article slot extraction from Q1, done once per article and cached rather than per pair, so it costs O(n) calls, not O(pairs).
- **Unanimity at temperature > 0.** Requiring 3 of 3 yes votes from the flash judge sampled at temperature > 0 triples judge calls on proposed merges only. Given the 0-2-point evidence it may help little on its own. Its value is as a refusal signal on uncertain pairs, which suits a precision-first bar.
- **Cross-family judging.** A second-family judge as a must-agree gate (deepseek plus another family, AND rule) is directly supported by PoLL's bias finding.
- **Grader overlap risk.** If the OPS-53 purity judge panel shares a family with the merge judge, correlated errors would make measured purity optimistic. The grader panel should exclude the merge-judge model, or at least report agreement both with and without it.

### Gaps
- No study found of self-consistency or AND-of-families specifically for binary same-event judgments, or of its precision/recall trade-off.
- The CoVe figures are unverified against the primary text.

## Q7. Which techniques target the listed failure types, with numbers: ranked catalogue for a CPU-only Python 3.9 pipeline with a flash LLM (~$0.50/day, ~2,000 articles/day)

### Takeaway
Ranked by expected purity gain on the observed failures, per unit of cost and risk:

1. Per-article LLM event signature (event line plus normalized slots) as a hard veto and atom splitter.
2. Signature-anchored star admission (members must not conflict with the moment's canonical signature).
3. A judge card that carries the signatures, asked factual "different?" questions.
4. Event-date anchoring.
5. Cross-family AND judge on remaining merges.
6. Distilled multilingual cross-encoder, which needs GPU for training.
7. Open-ended LLM cluster post-correction, ranked last on the evidence.

### Cited Findings
- **Evidence by failure type:**

  | Failure | Evidence |
  |---|---|
  | Different date (17 vs 27 Nov) | CDEC names different-time same-context pairs as a top false-positive class ([Ahmed et al. 2023](https://arxiv.org/html/2305.05672v1)); LLM-TLS gates candidates on the same stated event date ([Hu et al. 2024](https://aclanthology.org/2024.acl-long.390.pdf)) |
  | Different participant / branch / speaker | Different participants is a top false-positive class ([Ahmed et al. 2023](https://arxiv.org/html/2305.05672v1)); argument-enriched LLM elaborations cut same-type, different-argument false positives by 31% / 39% / 90% on ECB+ / GVC / FCC ([Min et al. 2024](https://arxiv.org/html/2406.02148v1)) |
  | Conflicting count / number | Nath's qualitative wins include a victim-count difference (5 vs 1+4) caught by argument-grounded rationales ([Nath et al. 2024](https://arxiv.org/html/2404.03196v1)) |
  | Follow-up step / changed decision / reaction (judge-approved related occurrences) | Zero-shot LLM pair deciders score 49.6-53.5 B³ on GVC vs 84.3 for a fine-tuned small model ([Nath et al. 2024](https://arxiv.org/html/2404.03196v1)); GPT-4 forces decisions on insufficient info ([Zhao et al. 2023](https://aclanthology.org/2023.conll-1.38/)) |

- **Signatures as keys vs as inputs.** Conjunctive argument-ID matching gives about 86-93% precision but low recall with LLM-built arguments (58-68 F1) ([Ahmed et al. 2024](https://arxiv.org/html/2404.08656v1)). Hence signatures belong in vetoes and judge inputs, not as the sole clustering key.
- **LLM re-checking of existing clusters is weak.** Post-correction gives about 0 gain and its reassignments are 55-57% accurate ([Viswanathan et al.](https://arxiv.org/html/2307.00524v1)).

### Inferences
1. **Per-article event signature + slot-conflict veto + atom split.**
   - How: extend the existing per-article extraction JSON with:
     - `event_line` ("YYYY-MM-DD: actor action object [place]");
     - `event_date` + `date_kind` + `explicit`;
     - `actor_canonical` (including branch or region, e.g. "DPD PDIP Jawa Tengah");
     - `action_verb_lemma`;
     - `key_numbers` [value, unit, what it measures].
   - Veto or split when two members carry explicit, same-kind, conflicting values.
   - Targets: all 4 within-atom failures, and part of the 9 judge merges (where the conflict is stated).
   - Cost: about 0 extra calls if folded into the existing extractor (about 1.4M input + 0.16M output tokens/day if run standalone).
   - Failure modes: about 5% unfaithful summaries (LLM-TLS 4.8%), relative-date errors, and actor-name variants that cause false splits. Mitigations: fire only on explicit values, and canonicalize actors through the existing entity_aliases.
   - Fit: high, since it is pure Python plus one API call per article.
2. **Signature-anchored star admission.**
   - How: each moment's canonical signature comes from its medoid. Every member, not only the worst pair, must be non-conflicting with it, and atoms join a moment only through the seed.
   - Targets: chaining across branches, which the edge check approximated at a 40% refusal cost.
   - Cost: none in LLM calls.
   - Failure mode: a bad medoid extraction poisons the whole moment. Mitigation: use a slot-wise majority across members.
3. **Judge card with signatures and factual "different?" questions.**
   - How: the card shows each branch's event lines and slots. The judge must first state, per branch, the date, actor and action it reads, and only then decide. This is a CoVe-style decomposition; an alternative is to let code compare the slots and send the judge only those pairs with no slot conflict.
   - Targets: the 9 related-occurrence merges, i.e. follow-up step, reaction or changed decision, where action or actor differs.
   - Cost: the same number of pair calls with slightly longer prompts.
   - Evidence level: indirect (Min, Nath).
4. **Event-date anchoring.** Covered under Q5.
5. **Cross-family must-agree judge,** with or without 3-sample unanimity, on merges that survive steps 1-3.
   - Cost: 2-4× calls on the surviving merge proposals only.
   - Evidence: PoLL. No same-event-specific numbers.
6. **Distilled cross-encoder.**
   - How: train on in-house hard pairs labelled by the panel and slots, then use it as a cheaper pre-judge or a third vote.
   - Fit: GPU for training; CPU inference is fine.
   - Evidence: strong in CDEC (fine-tuned small models beat zero-shot LLMs by 30+ B³ on GVC), but it needs labelled data.
7. **Open "does this member belong?" LLM cleaning:** lowest priority on the evidence.

### Gaps
- None of the techniques has a published purity number on Indonesian news or on a per-entity moment task. The 96/100 bar can only be tested in-house.
- The in-house dev draws plus the OPS-53 judge panel at the Wilson bound are the measuring instrument, per ADR-035.
- Whether the residual 9 judge merges carry an explicit slot conflict was not checked. If most do not (for example a reaction with the same date and actor class), steps 1-2 will not catch them, and steps 3, 5 or 6 are needed.

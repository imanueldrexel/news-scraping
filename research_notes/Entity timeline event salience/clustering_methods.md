# Clustering one entity's news into distinct events over time (temporal event clustering / TDT) for an Indonesian aggregator

Scope note: the published benchmarks below (News2013 / Rupnik et al. multilingual set, TDT, CrisisLTLSum, T17/Crisis/Entities) define a cluster as a *story* that usually spans several days (Miranda's English test set averages 39 docs per cluster). The target here is finer: several distinct events per day for one prolific entity. Numbers transfer as directional evidence, not as calibrated thresholds. Project facts used as context: today's newsletter uses average-linkage agglomerative clustering, cosine metric, `distance_threshold = NEWSLETTER_CLUSTER_DISTANCE = 0.30` (similarity >= 0.70), `NEWSLETTER_MIN_CLUSTER_SIZE = 2` — [newscrawler/core/constants.py:183-184](C:/Users/bdrex/Documents/Personal/news-scraping%202/newscrawler/core/constants.py), [newscrawler/core/newsletter_generator.py:581-582](C:/Users/bdrex/Documents/Personal/news-scraping%202/newscrawler/core/newsletter_generator.py).

## Q1. Which clustering methods exist, and how do they compare?

### Takeaway
The strongest published news-event clusterers (Miranda 2018 → Staykovski 2019 → Saravanakumar 2021 → Jiang 2021) all reach their numbers by **combining sparse lexical/entity similarity, a dense embedding, and a time kernel**; a dense embedding alone is the weakest single signal. LLM "same event?" judgments over a small retrieved candidate set (LLM-TLS, ACL 2024) are the 2023-2026 addition and are used as a precision gate, not as the whole clusterer. Topic-model approaches (BERTopic dynamic) and density clustering (HDBSCAN) are topic-level or need careful tuning and do not by themselves stop two same-entity events from merging.

### Cited Findings

**Classic TDT single-pass with a time window / decay (1998)**
- Yang, Pierce & Carbonell (SIGIR 1998) extended retrieval/clustering to event detection: F1 82% retrospective, 42% on-line, against manually labelled events — [SIGIR'98 abstract](https://people.eng.unimelb.edu.au/ammoffat/sigir98/abstracts/yang.html); [webis anthology](https://ir.webis.de/anthology/1998.sigirconf_conference-98.5).
- Their on-line method compares a new story only against a time window of the most recent N stories and down-weights older documents with a decay function; CMU's TDT-2 system later added temporal decay to the cluster-to-cluster similarity, and CMU's INCA is a single-pass incremental clusterer — secondary descriptions surfaced in [search results incl. CMU TDT papers](https://www.cs.cmu.edu/~jgc/publication/Learning_Approaches_Detecting_Tracking_IEEE_2000.pdf) (I could not open the 1998 full text; exact decay form unverified).

**Miranda et al. 2018 (EMNLP), "Multilingual Clustering of Streaming News"** — [arXiv 1809.00540](https://arxiv.org/abs/1809.00540), [HTML](https://arxiv.org/html/1809.00540v1), code: [github.com/priberam/news-clustering](https://github.com/priberam/news-clustering)
- Representation: TF-IDF sub-vectors over tokens, lemmas and named entities, each for title, body, and title+body; no metadata beyond text and timestamp — [arXiv HTML](https://arxiv.org/html/1809.00540v1).
- Time: Gaussian kernel f(t) = exp(-(t-μ)²/2σ²), μ = 0, **σ = 72 hours**; three time features per document–cluster pair (vs newest, mean, oldest doc in cluster) — [arXiv HTML](https://arxiv.org/html/1809.00540v1).
- Similarity = weighted sum of per-subvector cosines + time features; weights learned with SVM-rank (20 negative clusters per doc). New cluster when best score < τ (τ tuned on dev) or via an "SVM-merge" binary classifier — [arXiv HTML](https://arxiv.org/html/1809.00540v1).
- Effect of timestamps (F1/P/R %): English 92.7/92.9/92.5 → 94.1/98.2/90.3; German 90.7 → 97.1; Spanish 88.8 → 94.2. SVM-rank accuracy: tokens 85.5, +lemmas 85.9, +entities 86.5, +timestamps 96.9. English plain threshold search reached only 82.8 F1 vs 94.1 with SVM-merge — [arXiv HTML](https://arxiv.org/html/1809.00540v1).
- Dataset: English test 8,726 docs / 222 clusters (avg 39 docs/cluster); German 2,101/118; Spanish 2,177/149 — [arXiv HTML](https://arxiv.org/html/1809.00540v1).

**Staykovski et al. 2019 (Text2Story @ ECIR), "Dense vs. Sparse Representations for News Stream Clustering"** — [anthology](https://ir.webis.de/anthology/2019.ecir_workshop-2019text2story.8), [PDF](https://cris.unibo.it/retrieve/handle/11585/709220/e1dcb333-9b3f-7715-e053-1705fe0a6cc9/paper6.pdf)
- Builds a local topic graph and applies community detection; compares TF-IDF vs doc2vec and their combination; baseline NewsLens — [anthology listing via search](https://ir.webis.de/anthology/2019.ecir_workshop-2019text2story.8).
- Later papers summarise its conclusion as "sparse representations are better for this task" — [LREC 2024 paper](https://aclanthology.org/2024.lrec-main.1157.pdf); Saravanakumar 2021 explicitly disputes that claim for fine-tuned dense embeddings — [arXiv 2101.11059](https://ar5iv.arxiv.org/html/2101.11059). (I did not read the 2019 PDF myself.)
- B-Cubed on News2013 English: P 95.16 / R 93.66 / F1 94.41, 484 clusters (true 222) — as reported in [Saravanakumar et al. Table 1](https://ar5iv.arxiv.org/html/2101.11059).

**Saravanakumar et al. 2021 (EACL), "Event-Driven News Stream Clustering using Entity-Aware Contextual Embeddings"** — [arXiv 2101.11059](https://arxiv.org/abs/2101.11059), [ar5iv](https://ar5iv.arxiv.org/html/2101.11059)
- Streaming K-means variant; nine TF-IDF views (tokens/lemmas/entities × title/body/both) + mean-pooled BERT body embedding (P-BERT pretrained, C-BERT event-classification fine-tuned, S-BERT triplet event-similarity fine-tuned, E-S-BERT entity-aware + event-similarity) + Gaussian time similarity over day differences, clusters keep min/max/mean timestamps — [ar5iv](https://ar5iv.arxiv.org/html/2101.11059).
- Weighted-sum "c-score" with weights from a linear SVM trained with an adapted triplet loss (margin 1); new-cluster decision is a small neural net (new clusters ≈ 5% of training samples, SVMSMOTE oversampling) — [ar5iv](https://ar5iv.arxiv.org/html/2101.11059).
- B-Cubed F1: Laban & Hearst 2017 89.76; Miranda 2018 92.36; Staykovski 2019 94.41; Linger & Hajaiej 2020 93.86; **TF-IDF + E-S-BERT + Time 94.76** (P 94.28 / R 95.25, 276 clusters vs 222 true) — [ar5iv Table 1](https://ar5iv.arxiv.org/html/2101.11059).
- Ablations (B-Cubed F1): **E-S-BERT only 68.98**; E-S-BERT + Time 82.73; **TF-IDF only 86.36**; TF-IDF + Time 91.72; TF-IDF + E-S-BERT (no time) 88.18; with TF-IDF+Time: P-BERT 89.63, C-BERT 87.03, S-BERT 92.04 — [ar5iv](https://ar5iv.arxiv.org/html/2101.11059).
- Best model over 5 runs: 312 ± 27 clusters, F1 94.75 ± 0.59; on TDT Pilot: P 81.62 / R 95.89 / F1 88.18 — [ar5iv](https://ar5iv.arxiv.org/html/2101.11059).

**Jiang et al. 2021, "Topic Detection and Tracking with Time-Aware Document Embeddings"** (MIT/Stanford; arXiv 2112.06166, venue not stated on page) — [ar5iv](https://ar5iv.labs.arxiv.org/html/2112.06166)
- Fuses a sinusoidal day-index embedding with BERT tokens (concat + multi-head attention), triplet fine-tuned on event similarity — [ar5iv](https://ar5iv.labs.arxiv.org/html/2112.06166).
- Retrospective HDBSCAN on News2013: text-only BERT F1 75.04, E-BERT 75.79, time-fused SinPE-E-BERT 90.04. Online: TF-IDF + SinPE-E-BERT + TIME B-Cubed P 93.20 / R 97.14 / F1 95.13 (253 clusters) — [ar5iv](https://ar5iv.labs.arxiv.org/html/2112.06166).
- Time mainly helps **recurring events**: mean similarity between two daily stock-report clusters fell from 0.45 to 0.16 once time was included. On TDT-1 BERT methods slightly underperform TF-IDF retrospectively — [ar5iv](https://ar5iv.labs.arxiv.org/html/2112.06166).

**Story Forest (Liu et al., CIKM 2017; Tencent)** — [arXiv 1803.00189](https://arxiv.org/abs/1803.00189), [ar5iv](https://ar5iv.labs.arxiv.org/html/1803.00189)
- Two-level: keyword co-occurrence graph (edge if co-occur in ≥3 docs and conditional probability > 0.15 both ways) split into topics by betweenness-edge removal (KeyGraph); docs assigned to topic by TF-IDF cosine over a threshold — [ar5iv](https://ar5iv.labs.arxiv.org/html/1803.00189).
- **Within a topic, an SVM same-event pair classifier** (features: TF-IDF and TF cosine of content and title, similarity of first sentences) links documents, then community detection on that document graph yields events — [ar5iv](https://ar5iv.labs.arxiv.org/html/1803.00189).
- Story tree: event joins a story if keyword-set Jaccard passes a threshold and ≥1 title word shared; placement score = compatibility × coherence × exponential time penalty (constant not given) — [ar5iv](https://ar5iv.labs.arxiv.org/html/1803.00189).
- Event clustering on 3,500 annotated docs (homogeneity/completeness/V): Story Forest 0.960/0.965/0.962 vs KeyGraph 0.554/0.989/0.710 vs LDA+Affinity Propagation 0.620/0.947/0.749; 164,922 docs/day; ~26 s per day on a laptop (Java) — [ar5iv](https://ar5iv.labs.arxiv.org/html/1803.00189).

**LLM-assisted clustering (2023-2026)**
- Viswanathan et al. (TACL 2024, arXiv 2307.00524): LLM generates pseudo pairwise constraints (from ≤4 demos) for PCKMeans; approaches human-oracle semi-supervised clustering "at a fraction of the cost"; LLM post-clustering correction "provides limited upside" — [ACL Anthology](https://aclanthology.org/2024.tacl-1.18), [code](https://github.com/viswavi/few-shot-clustering).
- **LLM-TLS** (Hu, Moon & Ng, ACL 2024): incremental event clustering where an LLM is a pseudo-oracle for pairwise "same event?" / membership classification. New item embedded with gte-large, top **N = 20** similar items retrieved (Chroma), event track restricted by a **24-hour window**; for topic timelines, an LLM first writes a dated one-line event summary ("2002-07-17: Apple CEO Steve Jobs announces the iPod…"), candidates are filtered by a **same-date heuristic**, an LLM "yes" adds an edge, clusters = connected components of the event graph, ranked by node count — [ACL 2024 PDF](https://aclanthology.org/2024.acl-long.390.pdf), [code](https://github.com/nusnlp/LLM-TLS).
- LLM-TLS clustering on CrisisLTLSum test (fine-tuned Llama2-13B): Global P 87.27 / R 82.10 / F1 82.54 (~35 min); **Retrieval P 89.63 / R 79.74 / F1 81.94 (~7 min, 80% less time)**; outperforms prior TLS methods on Crisis and **Entities** (entity timelines: 47 timelines, avg 959 articles, avg 600 publication dates, avg 4,437 days) datasets — [ACL 2024 PDF](https://aclanthology.org/2024.acl-long.390.pdf).
- A follow-up (constrained TLS, arXiv 2412.17408) keeps LLM-TLS's pairwise judgement and adds an explicit check that event dates match, because "events with similar descriptions but different dates likely represent distinct occurrences" — [arXiv 2412.17408](https://arxiv.org/pdf/2412.17408) (search-snippet level; not read in full).
- NTS-CoT (arXiv 2606.13171, June 2026, preprint) targets LLM TLS hallucination (unfaithful summaries, omissions); its abstract does not describe the clustering step — [arXiv abs](https://arxiv.org/abs/2606.13171).

**Density / topic-model / graph methods**
- HDBSCAN: larger `min_cluster_size` merges previously separate clusters; `min_samples` sets conservativeness (more noise); `cluster_selection_epsilon` "ensures that clusters below the given threshold are not split up any further"; `leaf` selection "produc[es] many small homogeneous clusters" whereas default `eom` can return one or two large clusters plus small extras — [HDBSCAN docs](https://hdbscan.readthedocs.io/en/latest/parameter_selection.html).
- BERTopic dynamic topics fit **one global topic model** "as if there were no temporal aspect", then recompute c-TF-IDF representations per time bin — topics are not re-clustered per bin — [BERTopic docs](https://maartengr.github.io/BERTopic/getting_started/topicsovertime/topicsovertime.html).
- Louvain can yield badly connected (up to 25%) or disconnected (up to 16%) communities; Leiden adds a refinement phase guaranteeing internally connected communities and is faster — [Traag, Waltman & van Eck, Sci. Rep. 2019](https://ar5iv.arxiv.org/html/1810.08473).

### Inferences
- Single-pass incremental clustering (TDT, Miranda, Saravanakumar) is order-dependent and its errors are permanent; for a nightly batch over a closed window there is no need to pay that price — a batch method (agglomerative or graph) over the window can be used, re-run nightly.
- Story Forest's structure is the closest match to "entity → events": a coarse topic grouping (here: the entity) is split into events by a **pair classifier + graph clustering**. This is the pattern to copy, with the SVM replaced by a hand-weighted (or lightly learned) score and optionally an LLM gate.
- BERTopic dynamic topics do not solve the problem: a global topic like "Prabowo + cabinet" persists over time, and per-bin c-TF-IDF only changes its words, not its membership.
- HDBSCAN `eom` tends toward a few big clusters — the wrong bias when merging is the worst failure; if HDBSCAN is used at all, `leaf` selection + low `cluster_selection_epsilon` is the precision-oriented setting.
- Average/complete linkage and Leiden both resist chaining better than single-linkage/connected components. LLM-TLS's connected-components-of-LLM-edges would chain if any single LLM "yes" is wrong; with a prolific entity a stricter rule (e.g. a new member must be judged same-event with the cluster's medoid/summary, or with a majority of members) is needed.

### Gaps
- Shahaf & Guestrin "Connecting the Dots" (KDD 2010) and storyline/story-chain methods were not retrieved in this pass; they address chaining events into narratives (after clustering), not splitting an entity into events, so they matter for the timeline layer rather than this step.
- No published benchmark found that measures *intra-entity, intra-day* event separation (the president case); all benchmarks are story-level.
- Staykovski 2019's exact community detection algorithm and parameters were not read first-hand.

## Q2. How to combine semantic similarity, time distance and entity/keyword overlap; which time scales?

### Takeaway
The literature's working recipe is a **weighted sum** (not a product) of several cosine similarities plus a **Gaussian time kernel**, with weights learned by a ranking SVM; time adds 2–8 F1 points at story granularity and its removal hurts dense-only models most. Miranda's σ = 72 h is tuned for multi-day stories; event-level LLM pipelines use a 24 h window or a same-date rule. For one prolific entity, time cannot separate same-day events, so entity/keyword overlap **excluding the target entity** must carry the separation.

### Cited Findings
- Miranda: weighted sum of per-view cosines + Gaussian(Δt) features against newest/mean/oldest member, σ = 72 h; timestamps raise SVM-rank accuracy 86.5 → 96.9 and precision (English 92.9 → 98.2) — [arXiv HTML](https://arxiv.org/html/1809.00540v1).
- Saravanakumar: Gaussian over day differences, μ and σ tuned; time is the largest single add for dense (E-S-BERT 68.98 → 82.73) and sparse (86.36 → 91.72) models — [ar5iv](https://ar5iv.arxiv.org/html/2101.11059).
- Entity sub-vectors help but modestly in Miranda's ranker (+0.6 accuracy over lemmas) — [arXiv HTML](https://arxiv.org/html/1809.00540v1). Entity-aware fine-tuning (E-S-BERT) gives the best dense model in Saravanakumar — [ar5iv](https://ar5iv.arxiv.org/html/2101.11059).
- Story Forest uses an exponential time penalty in story placement and keyword-set Jaccard + ≥1 shared title word for story matching — [ar5iv](https://ar5iv.labs.arxiv.org/html/1803.00189).
- LLM-TLS: 24-hour candidate window (event TLS) and same-date filter (topic TLS) — [ACL 2024 PDF](https://aclanthology.org/2024.acl-long.390.pdf); constrained TLS adds an explicit date-equality check — [arXiv 2412.17408](https://arxiv.org/pdf/2412.17408).
- Time-aware embeddings separate recurring same-template events (daily stock reports 0.45 → 0.16 similarity) — [Jiang et al.](https://ar5iv.labs.arxiv.org/html/2112.06166).
- TDT systems used a hard window (last N stories) plus decay — [CMU TDT secondary description](https://www.cs.cmu.edu/~jgc/publication/Learning_Approaches_Detecting_Tracking_IEEE_2000.pdf).

### Inferences (proposed, not from a source — calibrate before use)
- Use **additive** combination with a **hard window** rather than `sim × exp(-Δt/τ)`: multiplication lets a tiny Δt prop up a weak content match (exactly the president failure: two same-day events look "close in time"), while an additive score with a time *penalty* only ever subtracts. Concretely: `score = w_e·cos_emb + w_t·cos_title_tfidf + w_k·jaccard(other_entities) + w_g·gauss(Δt; σ)`, and a hard constraint `Δt ≤ W`.
- Compute entity overlap on the article's *other* entities (drop the timeline entity itself and very frequent co-entities, e.g. "Indonesia", "pemerintah"), weighted by IDF. For the president, the target entity is in every article and carries zero information; the co-entities (a minister, a city, a company, a country) are what distinguish "Prabowo meets Xi" from "Prabowo opens a toll road".
- Same for title lexical overlap: TF-IDF on titles with the entity's own aliases stopped out.
- Time scales: σ ≈ 24 h for event similarity (between LLM-TLS's 24 h/same-date and Miranda's 72 h story scale); hard window W = 72 h for joining an existing event (developing events, follow-ups); events older than ~7 days are closed (new article starts a new event and links to the old one at the storyline layer instead). Publication time of day (`sitemaps.published_at`) allows hours rather than days for Δt.
- Require an **evidence floor** independent of the weighted sum: two articles may join only if they share ≥1 IDF-salient co-entity *or* ≥1 salient non-entity title keyword (Story Forest's "≥1 shared title word" rule). This is the cheapest guard against the worst failure.

### Gaps
- No source gives a validated σ or weight set for event (sub-day) granularity, or for Indonesian.
- No published comparison of product vs sum combination for event clustering was found; the argument above is reasoning, not evidence.

## Q3. Embedding choice: do general sentence embedders separate distinct events about the same entity? Title vs lead; MiniLM vs e5 for Indonesian

### Takeaway
Evidence says **general (non-fine-tuned) embeddings are topic-level and weak at event separation**: dense-only clustering is ~20 B-Cubed F1 points below TF-IDF+time, and even event-fine-tuned BERT alone loses to TF-IDF alone. Use the existing MiniLM lead embedding as one signal, not the decider; there is no direct evidence that e5-large separates same-entity events better for Indonesian.

### Cited Findings
- E-S-BERT (event-similarity fine-tuned) alone: 68.98 B-Cubed F1 vs TF-IDF alone 86.36; pretrained P-BERT with TF-IDF+time 89.63 vs triplet event-fine-tuned S-BERT 92.04 — [Saravanakumar ar5iv](https://ar5iv.arxiv.org/html/2101.11059).
- Text-only BERT under HDBSCAN: F1 75.04 vs time-fused 90.04; BERT slightly below TF-IDF on TDT-1 — [Jiang et al.](https://ar5iv.labs.arxiv.org/html/2112.06166).
- Staykovski (as summarised by later work): sparse TF-IDF better than doc2vec for story discovery — [LREC 2024](https://aclanthology.org/2024.lrec-main.1157.pdf).
- Miranda and Saravanakumar compute separate title, body and title+body views and let the ranker weigh them; Story Forest's same-event classifier uses title cosine and **first-sentence** similarity as features — [Miranda HTML](https://arxiv.org/html/1809.00540v1), [Story Forest ar5iv](https://ar5iv.labs.arxiv.org/html/1803.00189).
- SemEval-2022 Task 8 (multilingual news article similarity; ~10,000 pairs, 18 language combinations, 7 similarity dimensions) — best systems 0.818 correlation, below human agreement; EMBEDDIA found STS sentence representations strongest among its approaches — [task overview](https://aclanthology.org/2022.semeval-1.155/); Indonesian is not among its languages (inferred from the listed language set; not verified in the overview text).
- Indonesian embeddings: LazarusNLP reports multilingual-e5-large 70.04 accuracy on MTEB Indonesian intent classification; on machine-translated STS-B, multilingual-e5-base 79.72 vs paraphrase-multilingual-mpnet-base-v2 83.83 (tables have internal inconsistencies; STS is MT data) — [LazarusNLP](https://lazarusnlp.github.io/indonesian-sentence-embeddings). SEA-BED (2025) is a human-formulated SEA benchmark incl. Indonesian (169 datasets, 9 tasks, 10 languages, 71% human-formulated) — [arXiv 2508.12243](https://arxiv.org/html/2508.12243v2).
- Project fact: the MiniLM embedding covers only ~128 tokens (≈ first two paragraphs) — repo CLAUDE.md / ADR-008.

### Inferences
- A lead-paragraph MiniLM embedding for "Prabowo inaugurates X" vs "Prabowo meets Y" will be close because both leads are dominated by the same subject, title and ceremonial vocabulary; this is the topic-level bias the ablations quantify. Expect cosine ≥ 0.7 between different events of the same entity on the same day, i.e. today's newsletter threshold (distance 0.30) would merge them if used unchanged for entities.
- Title-level sparse overlap (minus the entity name) is likely the most discriminative cheap signal, consistent with Story Forest using title + first-sentence features.
- e5-large is worth an A/B only as a second dense view; it costs a re-embed of ~270k articles (title + lead) and the evidence for event-level gain is absent. Fine-tuning a small event-similarity head (triplet loss, as S-BERT/E-S-BERT) on syndicated pairs as positives and same-entity same-day different-event pairs as negatives is the evidence-backed way to make dense vectors event-level.

### Gaps
- No study found comparing MiniLM vs e5 vs others on Indonesian *event* similarity, or title vs lead embeddings for event (not topic) separation.
- The multilingual-e5 technical report (arXiv 2402.05672) was found but not read; prefix ("query:"/"passage:") behaviour for symmetric similarity not verified here.

## Q4. Handling near-duplicate syndicated articles before clustering

### Takeaway
Collapse near-duplicates first (they are guaranteed same-event and otherwise inflate density and pull centroids); 64-bit SimHash with Hamming distance ≤ 3 is the established web-scale setting, and dedup groups double as free positive labels for tuning.

### Cited Findings
- Manku, Jain & Das Sarma (WWW 2007): for 8 billion pages, 64-bit simhash fingerprints with Hamming threshold k = 3 are reasonable; near-duplicates' fingerprints differ in few bits — [WWW 2007 PDF](https://www.www2007.cpsc.ucalgary.ca/papers/paper215.pdf).
- Story Forest stresses that its input is "long, redundant documents" and handles redundancy at the event step (events = documents with highly similar information) — [arXiv 1803.00189](https://arxiv.org/abs/1803.00189).

### Inferences
- Practical rule for this corpus: same day (±24 h) and (SimHash Hamming ≤ 3 on title+lead shingles, or MiniLM cosine ≥ ~0.95 with title token Jaccard ≥ ~0.6). Keep one representative per group (earliest, or the most complete outlet) for clustering, carry the group's outlet count as a salience feature, and attach all members to the representative's event afterwards.
- Cross-outlet syndication (e.g. Antara copy republished by regional portals) is the main source; per-outlet duplicates (same article in two sections) are the second.

### Gaps
- No Indonesian-specific measurement of syndication rates was found; the cosine/Jaccard thresholds above are proposals to check on the store.

## Q5. Tuning cluster size / thresholds without gold labels

### Takeaway
Published systems tune τ on a labelled dev set; without one, build **silver pairs** from structure the data already has (syndicated duplicates = must-link; same entity, same day, disjoint co-entities and different title keywords = cannot-link) and audit purity with LLM judgments, choosing the threshold that holds impurity under a bound rather than maximising F1.

### Cited Findings
- Miranda tunes τ by search on a dev set; a plain threshold reached 82.8 F1 vs 94.1 for a learned merge classifier — the threshold choice is sensitive — [arXiv HTML](https://arxiv.org/html/1809.00540v1).
- Saravanakumar replaces the threshold with a learned new-cluster classifier (new clusters ~5% of samples) — [ar5iv](https://ar5iv.arxiv.org/html/2101.11059).
- LLMs as pseudo-oracles: LLM-generated pairwise constraints approach human-oracle clustering at a fraction of the cost — [Viswanathan et al. TACL 2024](https://aclanthology.org/2024.tacl-1.18); LLM-TLS uses an LLM same-event judge, reaching 89.63 precision — [ACL 2024 PDF](https://aclanthology.org/2024.acl-long.390.pdf).
- Cluster count is a usable sanity signal: systems over-split modestly (276–484 predicted vs 222 true clusters) even at ~94 F1 — [ar5iv Table 1](https://ar5iv.arxiv.org/html/2101.11059).

### Inferences
- Procedure: (1) sample clusters from the top-N prolific entities; (2) ask the project's existing judge panel (OPS-53 / ADR-035, per repo workflow) "are all these articles about the same event?" on cluster pairs and members; (3) report the impurity rate with a Wilson upper bound; (4) pick the loosest threshold whose impurity upper bound is under the agreed bar (e.g. ≤ 5%), then check over-splitting by asking the judge about the nearest pair of *distinct* clusters on the same day.
- Learn the score weights from silver pairs with logistic regression (a light analogue of Miranda's SVM-rank) instead of hand-setting them once ~1–2k silver pairs exist.
- Monitor drift with cheap statistics: clusters per entity-day, share of singletons, largest cluster size per entity-day (a sudden giant cluster for the president is a merge alarm).

### Gaps
- No source found on gold-free threshold selection specific to event clustering; silhouette-style internal indices were not investigated and are known (general knowledge, unsourced here) to favour topic-level groupings.

## Q6. Computational cost for thousands of entities nightly

### Takeaway
Cost is dominated by the few most prolific entities and is small if clustering is confined to time windows; LLM calls must be limited to borderline merges retrieved by embedding (LLM-TLS's retrieval mode cut runtime 80% at a 0.6-point F1 cost).

### Cited Findings
- Story Forest processes ~165k docs/day in ~26 s per day on a laptop; event clustering O(N_e), story growth O(T·N_e·N_s) — [ar5iv](https://ar5iv.labs.arxiv.org/html/1803.00189).
- LLM-TLS: retrieval mode (top-20 candidates) ~7 min vs global ~35 min per experiment, F1 81.94 vs 82.54 — [ACL 2024 PDF](https://aclanthology.org/2024.acl-long.390.pdf).
- Leiden is faster than Louvain with better partitions — [Traag et al. 2019](https://ar5iv.arxiv.org/html/1810.08473).

### Inferences (back-of-envelope, from the stated corpus size)
- 90k articles/month ≈ 3k/day; an entity in 10% ≈ 300 articles/day, ~900 in a 72 h window → ~400k pairs per window: trivial in NumPy (384-dim dot products), well under a second. Full 3-month average linkage on ~27k articles for one entity would need a 27k² distance matrix (~2.9 GB float32) — avoid by clustering per sliding window (day ± 72 h) with a sparse connectivity constraint, or by building a sparse kNN graph (k ≈ 20–30 within window) and running Leiden / constrained agglomerative on it.
- Long-tail entities (most of the "thousands") have < 20 articles/window; their total cost is negligible. Nightly work is incremental: only windows touched by new articles are re-clustered.
- LLM budget: if only pairs in an uncertain score band are judged (say 5–10% of candidate merges, top-few prolific entities), daily calls are in the hundreds to low thousands; with the project's SumoPod budget this must be capped and logged in `api_usage_log` like other jobs.

### Gaps
- No measured runtime on this store; the numbers above are arithmetic estimates.

## Q7. Recommendation: method, defaults, fallback

### Takeaway
Recommend a **batch, windowed, precision-first pipeline**: dedupe syndication → per-entity candidate graph within a 72 h window scored by an additive mix of MiniLM-lead cosine, title TF-IDF cosine (entity aliases stopped), co-entity IDF-Jaccard (target entity removed) and a Gaussian time term (σ ≈ 24 h), with an evidence floor → **average-linkage agglomerative clustering (or Leiden on the thresholded graph) at a strict threshold** → **LLM "same event?" gate only for merges in an uncertain band**, with dates in the prompt. Fallback without LLM: the same pipeline with a stricter threshold and the mandatory shared-co-entity/keyword rule.

### Cited Findings (the evidence each design choice rests on)
- Sparse lexical/entity + dense + time beats any single signal; dense-only is weakest — [Saravanakumar](https://ar5iv.arxiv.org/html/2101.11059), [Miranda](https://arxiv.org/html/1809.00540v1), [Jiang](https://ar5iv.labs.arxiv.org/html/2112.06166).
- Pair classifier + graph clustering inside a coarse grouping is the proven event-splitting structure — [Story Forest](https://ar5iv.labs.arxiv.org/html/1803.00189).
- LLM pairwise same-event judgments over embedding-retrieved candidates with date constraints give ~90% precision cheaply — [LLM-TLS](https://aclanthology.org/2024.acl-long.390.pdf); date equality as an explicit guard — [arXiv 2412.17408](https://arxiv.org/pdf/2412.17408).
- Leiden guarantees connected communities (no disconnected merges) — [Traag et al.](https://ar5iv.arxiv.org/html/1810.08473).
- Near-duplicate collapse via SimHash k = 3 — [Manku et al.](https://www.www2007.cpsc.ucalgary.ca/papers/paper215.pdf).
- Today's newsletter: average linkage, cosine distance 0.30 — [constants.py](C:/Users/bdrex/Documents/Personal/news-scraping%202/newscrawler/core/constants.py).

### Inferences — proposed defaults (starting points to calibrate on silver pairs + judge panel; none is sourced as optimal)
1. **Input set**: articles where the entity is in the title or first two paragraphs; one representative per syndication group (same ±24 h, SimHash Hamming ≤ 3 or MiniLM cos ≥ 0.95 and title Jaccard ≥ 0.6).
2. **Candidates**: pairs with Δt ≤ 72 h (use `published_at` hours when present, else date); per article keep top-k = 30 neighbours by MiniLM cosine within the window.
3. **Pair score** (each term in [0,1]): `0.35·cos_MiniLM_lead + 0.30·cos_title_tfidf(entity aliases removed) + 0.25·idf_jaccard(co-entities minus target) + 0.10·exp(-Δt²/(2·24h²))`. Evidence floor: share ≥ 1 co-entity with IDF above the median **or** ≥ 1 non-entity title keyword; otherwise the pair is cannot-link.
4. **Clustering**: average-linkage agglomerative on `1 - score` over the windowed candidate graph (sparse connectivity; non-candidates = distance 1), threshold **score ≥ 0.55** to start (stricter than the newsletter's 0.70 raw cosine because the entity-free terms pull the score down); cap Δt inside a cluster at 72 h from its first article (a later article opens a new event linked at the timeline layer). Alternative: Leiden (CPM objective, resolution tuned) on the graph of edges with score ≥ 0.55.
5. **Prolific-entity gate** (entities with > ~30 articles/day): send merges whose linkage score is in [0.45, 0.65] to an LLM with both clusters' dated titles + leads: "Same real-world event (same action, same date, same counterpart)? yes/no"; merge only on yes; never merge across different stated event dates.
6. **Fallback (no LLM / budget exhausted)**: same pipeline, threshold raised to 0.65, evidence floor mandatory, and for prolific entities additionally require Δt ≤ 36 h; accept over-splitting (duplicate events on a timeline are cheaper than merged events).
7. **Not recommended as primary**: single-pass incremental (order-dependent, permanent errors); HDBSCAN `eom` (bias toward large clusters); BERTopic dynamic (global topics, not events); raw time-decay multiplication `sim·exp(-Δt/τ)` (time proximity inflates same-day different-event pairs).
8. **Upgrade path once silver data exists**: learn the four weights by logistic regression on silver pairs (Miranda-style learned weighting); optionally triplet-fine-tune a small head on MiniLM/e5 embeddings for event similarity (S-BERT/E-S-BERT evidence: 89.63 → 92.04 F1 when switching pretrained to event-fine-tuned inside TF-IDF+time).

### Gaps
- All thresholds/weights above are untested on this corpus; they need an experiment (EXPERIMENTS.md) measuring impurity with the judge panel before a build ticket, per the repo's ADR-035 workflow.
- No 2025-2026 peer-reviewed paper was found that evaluates LLM-gated clustering specifically for single-entity multi-event days; NTS-CoT (2026) and the constrained-TLS follow-up are the most recent, and only LLM-TLS gives clustering numbers.

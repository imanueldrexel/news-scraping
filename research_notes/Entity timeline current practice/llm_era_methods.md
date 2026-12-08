# LLM-era (2023-2026) methods for news event clustering and timeline construction

Scope: where an LLM takes part in event clustering or timeline building, with reported numbers and cost, to place an LLM in a nightly per-entity "key moments" pipeline (~3k Indonesian articles/day, ~30 portals, ~$1.5/day LLM budget on DeepSeek/GLM flash-class models, MiniLM + multilingual-e5-large embeddings already in place, owner's worst failure = one cluster mixing two events).

Reading note: "reported" = a number in the paper's own tables; "claim" = an abstract-level statement with no number I could verify. Research done 2026-11-24 with ~20 search/fetch calls; LLM-TLS was read in full, others from abstracts/HTML.

## 1. LLM-TLS (Hu et al., ACL 2024) and successor timeline systems (2024-2026)

### Takeaway
LLM-TLS is the clearest, best-measured template for our case: embed -> retrieve top-N candidates in a time window -> LLM yes/no "same event?" judge -> event graph -> rank clusters by size -> chronological timeline. It reports 89.6 precision for the retrieval-blocked judge and shows that asking a strong LLM (GPT-4) to cluster directly is both worse and unstable. Successors (CHRONOS, TIM, DTELS, TimelineReasoner) target open-domain, retrieval-from-the-web timelines and publish little that transfers to a closed nightly corpus.

### Cited Findings
- **LLM-TLS: authors, venue.** "From Moments to Milestones: Incremental Timeline Summarization Leveraging Large Language Models", Qisheng Hu, Geonsik Moon, Hwee Tou Ng (NUS), ACL 2024 long, pp. 7232-7246. Code: github.com/nusnlp/LLM-TLS. — [ACL Anthology](https://aclanthology.org/2024.acl-long.390)
- **LLM-TLS: the LLM is Llama2-13B** (fine-tuned with LoRA for the tweet task, few-shot prompted for the news "topic TLS" task). It acts as a "pseudo-oracle" for pairwise membership classification, modelled on crowdsourced clustering. — [LLM-TLS PDF](https://aclanthology.org/2024.acl-long.390.pdf)
- **LLM-TLS topic pipeline (news), step by step** (Algorithm 2): (1) on each new article, the LLM writes a one-shot *keyword-focused event summary* in a fixed format "YYYY-MM-DD: who did what" (e.g. "2002-07-17: Apple CEO Steve Jobs announces the iPod at MacWorld in New York"); (2) the summary is embedded with gte-large and the top N similar summaries are retrieved from a vector DB (Chroma); (3) a *date heuristic* keeps only candidates with the same date; (4) the LLM answers "same event?" per candidate and a yes adds a graph edge; (5) clusters = connected events; (6) clusters ranked by node count, top l kept, TextRank over GTE embeddings picks k representative descriptions per cluster; (7) sorted by time. — [LLM-TLS PDF](https://aclanthology.org/2024.acl-long.390.pdf)
- **LLM-TLS: candidate blocking is the key efficiency lever.** For the tweet stream (CrisisLTLSum), the RETRIEVAL mode (top N=20 within a 24-hour window) scored P 89.63 / R 79.74 / F1 81.94 vs GLOBAL (compare to every timeline) P 87.27 / R 82.10 / F1 82.54, in 7 vs 35 GPU-minutes (80% less time). Blocking *raised* precision and cost about 0.6 F1. — [LLM-TLS PDF](https://aclanthology.org/2024.acl-long.390.pdf)
- **LLM-TLS: N barely matters.** On ENTITIES, N=10/20/50 gave AR-1 0.092/0.091/0.093, Date-F1 0.235/0.242/0.240. — [LLM-TLS PDF](https://aclanthology.org/2024.acl-long.390.pdf)
- **LLM-TLS: the per-article LLM event summary is what carries the gain** (ablation, ENTITIES): headline as the event representation AR-1 0.038 / AR-2 0.009 / Date-F1 0.142; first sentence 0.040 / 0.011 / 0.134; first 3 sentences 0.032 / 0.008 / 0.147; LLM event summary 0.091 / 0.040 / 0.242. — [LLM-TLS PDF](https://aclanthology.org/2024.acl-long.390.pdf)
- **LLM-TLS: topic TLS results vs prior SOTA** (AR-1 / AR-2 / Date-F1): T17 LLM-TLS-hybrid 0.125 / 0.041 / 0.558 vs DATEWISE 0.120 / 0.035 / 0.544; CRISIS 0.111 / 0.031 / 0.337 vs 0.089 / 0.026 / 0.295; ENTITIES 0.099 / 0.043 / 0.254 vs 0.057 / 0.017 / 0.205. The biggest margin is on ENTITIES (47 entity timelines, avg 959 articles, avg 4,437 days), which is the dataset closest to a per-entity timeline. The plain (non-hybrid) LLM-TLS was *below* DATEWISE on T17 Date-F1 (0.528 vs 0.544). — [LLM-TLS PDF](https://aclanthology.org/2024.acl-long.390.pdf)
- **LLM-TLS: direct LLM clustering fails.** Prompting GPT-4 (gpt-4-1106-preview) to split 10 sampled timelines of noisy tweets into clusters gave mean F1 56.65 with SD 16.08 over 5 trials; the pairwise Llama2-13B pipeline gave 87.26 with SD 4.95. — [LLM-TLS PDF](https://aclanthology.org/2024.acl-long.390.pdf)
- **LLM-TLS: hallucination rate of the event summaries.** In 1,000 random article/summary pairs from ENTITIES, 4.8% had factual inconsistencies (GPT-4 screen + manual check). — [LLM-TLS PDF](https://aclanthology.org/2024.acl-long.390.pdf)
- **LLM-TLS: compute.** On one A100 with Llama2-13B (vLLM): topic T17 2 h 12 min, CRISIS 7 h 12 min, ENTITIES 18 h 15 min; hybrid input (all HeidelTime-dated sentences also clustered) 6 h 42 min / 32 h 35 min / 36 h 20 min. No dollar cost or call count is given. — [LLM-TLS PDF](https://aclanthology.org/2024.acl-long.390.pdf)
- **CHRONOS** ("Unfolding the Headline: Iterative Self-Questioning for News Retrieval and Timeline Summarization", Wu et al., arXiv Jan 2025, Findings of NAACL 2025): open-domain RAG; an LLM asks itself follow-up questions, retrieves news per question, builds a timeline per round and merges. Authors claim competitive results with closed-domain SOTA. — [arXiv 2501.00888](https://arxiv.org/abs/2501.00888); [ACL Anthology](https://aclanthology.org/2025.findings-naacl.248)
- **Critique of CHRONOS** by R2A-TLS (Findings of EMNLP 2025): effectiveness limited by the number of self-questioning iterations, noise in open-source data, and dependence on initial retrieval quality. — [R2A-TLS, EMNLP 2025 Findings](https://preview.aclanthology.org/author-page-yu-wang-polytechnic/2025.findings-emnlp.40.pdf) (via search snippet; not read in full)
- **TIM** (Hu, Hu, Yu, Zhang, Bao; arXiv 22 Jun 2025): a purpose-trained "Timeline Intelligence Model" for open-domain TLS; instruction tuning to filter topic-irrelevant content + "dual-alignment reward learning" (semantic + temporal). Dataset >1,000 topics, >3,000 annotated TLS instances. Authors state general LLMs include irrelevant details or wrong dates. No numbers on the abstract page. — [arXiv 2506.21616](https://arxiv.org/abs/2506.21616)
- **DTELS** (Zhang et al., arXiv 14 Nov 2024, under review): timelines at user-chosen granularity; evaluation on Informativeness, Granular Consistency, Factuality, Coherence; authors report that even the most advanced LLMs struggle to be both informative and granularity-consistent. No numbers on the abstract page. — [arXiv 2411.09297](https://arxiv.org/abs/2411.09297)
- **TimelineReasoner** (Zhang, Li, Dou, Renmin Univ.; arXiv v1 3 Apr 2026): agentic, reasoning-model TLS with a Global Cognition stage (global event memory) and Detail Exploration stage (Event Scraper, Timeline Updater, Supervisor that detects gaps and drives retrieval). Authors claim it beats LLM-based TLS on open-domain sets and matches/exceeds SOTA closed-domain. Abstract names no model, dataset or number. — [arXiv 2605.12518](https://arxiv.org/abs/2605.12518)

### Inferences
- The LLM-TLS topic pipeline maps almost one-to-one onto a nightly per-entity job: our "topic keywords" are the entity's name/aliases; our blocking is the entity + a date window; our LLM judge is a cheap flash model in place of Llama2-13B. Its retrieval mode is the configuration to copy, not GLOBAL.
- LLM-TLS's same-date filter is a strong precision device (two events on different days cannot merge), but it also means LLM-TLS never builds multi-day events; a "key moments" timeline that wants one node per multi-day story would need a looser window and therefore a stricter judge.
- The agentic successors (CHRONOS, TimelineReasoner, TIM) solve "find the news on the web"; we already have the corpus, so their extra calls buy nothing for us and their published evidence is abstract-level only.

### Gaps
- No TimelineReasoner, TIM or DTELS numbers or token costs were obtainable from abstract pages; full PDFs were not read.
- LLM-TLS gives GPU-hours, not tokens or LLM call counts; per-article call cost for the topic pipeline must be estimated (see section 7).
- I found no published LLM-TLS replication with a cheap API model (DeepSeek/GLM class) or on a non-English corpus.

## 2. LLM-as-clusterer methods (ClusterLLM, IDAS, k-LLMmeans, Viswanathan et al., LLMEdgeRefine)

### Takeaway
These methods were built and benchmarked on intent/emotion/entity-name datasets with tens to hundreds of large clusters, not on news events with thousands of small clusters. The cheapest consistently useful role is per-item LLM text enrichment (keyphrases) before embedding. LLM post-hoc correction of uncertain points is the weakest role: the LLM is close to a coin flip on exactly those points.

### Cited Findings
- **Viswanathan et al., "Large Language Models Enable Few-Shot Clustering"** (TACL vol. 12, 2024; arXiv Jul 2023): LLM before clustering (keyphrase expansion appended to the embedding), during (LLM pseudo-oracle pairwise constraints into PCKMeans) and after (LLM correction of low-confidence points). Model gpt-3.5-turbo-0301. — [ACL Anthology](https://aclanthology.org/2024.tacl-1.18); [arXiv 2307.00524](https://arxiv.org/html/2307.00524v1)
- **Viswanathan: keyphrase expansion wins at the lowest cost.** Entity canonicalization (avg of macro/micro/pair F1): OPIEC59k KMeans 76.7 -> keyphrase 80.0 (PCKMeans 78.7, correction 78.4); ReVerb45k 82.7 -> 84.2 (PCKMeans 82.5, correction 82.5). Text clustering ACC: Bank77 64.0 -> 65.3; CLINC 77.7 -> 79.4; Tweet 57.5 -> 62.0 (PCKMeans 65.3 best on Tweet). — [arXiv 2307.00524](https://arxiv.org/html/2307.00524v1)
- **Viswanathan: dollar cost (gpt-3.5, 2023 prices)**: keyphrase ~$0.95-$2.24 per dataset of 2-4.5k items (one call per item; $10.66 for ReVerb's 12k); pairwise constraints (20,000 LLM-labelled pairs) ~$10-$42; correction ~$2.80-$12.73. (Column mapping inferred from the table header by the fetch tool; treat as approximate.) — [arXiv 2307.00524](https://arxiv.org/html/2307.00524v1)
- **Viswanathan: LLM accuracy collapses on the uncertain band.** Overall pseudo-oracle pairwise accuracy 86.7% (OPIEC), 95.0% (CLINC), 96.8% (Tweet); but on the 500 lowest-confidence points the LLM's reassignments were correct only 55.0% / 57.0% / 89.7% of the time. Authors: post-correction gives only small gains, and pseudo-oracle clustering is sensitive to noisy oracle labels. — [arXiv 2307.00524](https://arxiv.org/html/2307.00524v1)
- **ClusterLLM** (Zhang, Wang, Shang; EMNLP 2023): LLM answers triplet questions ("which of B, C is closer to A?") on points a small embedder finds ambiguous, used to fine-tune the embedder; plus pairwise "same category?" questions to choose the granularity level of a hierarchy. Reported average cost ~$0.6 per dataset; authors claim consistent gains on 14 datasets. — [arXiv 2305.14871](https://arxiv.org/abs/2305.14871)
- **k-LLMmeans** (Diaz-Rodriguez; arXiv Feb 2025, revised to v5 Feb 2026): k-means where every l iterations each centroid is replaced by the embedding of an LLM summary of sampled cluster members; calls = k x number of summary steps, independent of n (e.g. 750 calls for CLINC k=150; 135 for GoEmo k=27; 90 for MASSIVE-D k=18). A mini-batch streaming variant is included; v4/v5 add an LLM-free k-NLPmeans. — [arXiv 2502.09667](https://arxiv.org/html/2502.09667v2)
- **k-LLMmeans vs LLM baselines (ACC/NMI, e5-large, baseline numbers as reported by Feng et al. with GPT-3.5):** CLINC k-means 73.8/90.8, k-LLMmeans 77.2/92.5 (750 calls), ClusterLLM 83.8/94.0 (1,618 calls), IDAS 81.4/92.4 (4,650 calls), LLMEdgeRefine 86.8/94.9 (1,350 calls). GoEmo: k-LLMmeans 24.2/24.3 (135), ClusterLLM 26.8/23.9 (1,618), IDAS 30.6/25.6 (3,011), LLMEdgeRefine 34.8/29.7 (895). MASSIVE-D: 62.3/65.9 (90), 60.9/68.8, 53.5/63.9, 63.1/68.7. So LLMEdgeRefine leads on accuracy at ~1-1.6k calls per dataset; k-LLMmeans is cheapest. — [arXiv 2502.09667](https://arxiv.org/html/2502.09667v2)
- **k-LLMmeans streaming (StackExchange 2020, 69k posts, 35 groups):** mini-batch k-LLMmeans 75.4/81.6 vs full-data k-means 73.4/80.6 vs mini-batch k-means 67.0/78.2. — [arXiv 2502.09667](https://arxiv.org/html/2502.09667v2)
- **k-LLMmeans stated limitations:** errors in embeddings or LLM summaries propagate; prompt design matters; few-shot sampling may fail for heterogeneous clusters. — [arXiv 2502.09667](https://arxiv.org/html/2502.09667v2)
- **EpiMine** (Kargupta et al., ACL 2025 main; arXiv Aug 2024): unsupervised episode detection inside a key event; candidate episodes from shifts in discriminative term combinations, then an LLM refines candidates. Reports a 59.2% average gain across metrics on three episode-annotated datasets; authors state LLMs alone "suffer with long contexts typical of news corpora". — [arXiv 2408.04873](https://arxiv.org/abs/2408.04873)

### Inferences
- k-means-family methods (k-LLMmeans, PCKMeans) need k and assume a few large clusters. News stories are the opposite: the Slovene story benchmark (section 5) has 4,028 stories in 6,400 articles, 3,199 of them singletons. These methods do not fit the event-clustering problem; their lesson (LLM enrichment before embedding, LLM summaries as cluster representatives) does.
- Viswanathan's 55-57% accuracy on low-confidence points is a direct warning for a "borderline band" judge: the band is where the LLM is least reliable, so the judge must be allowed to abstain and the default on abstain must be "do not merge" (the owner's precision priority).
- LLMEdgeRefine (edge refinement after agglomerative clustering) is the closest published analogue to an "LLM-guided agglomerative merge" step; I have only its numbers as quoted in k-LLMmeans, not its own paper.

### Gaps
- IDAS and LLMEdgeRefine primary papers were not fetched; their call counts above are second-hand (k-LLMmeans Table 3 citing Feng et al.).
- No LLM-as-clusterer paper reports pairwise *precision* separately from accuracy, so "does it avoid mixing?" is not directly measured anywhere I found.
- No "LLM as cluster judge" paper specific to news events (judge whether a whole cluster is one event) was found.

## 3. LLM-written per-article event summaries as the clustering representation

### Takeaway
Evidence conflicts. LLM-TLS shows a structured, entity/keyword-focused "date: who did what" summary beats headline or lead sentences by more than 2x on ENTITIES. A 2025 Slovene story-identification study found generic summarization *lowered* clustering quality for every embedding model. The difference is plausibly the summary's form: a targeted event line, used to *add* signal for a judge, helps; a generic summary that *replaces* full text for an embedder loses details.

### Cited Findings
- LLM-TLS ablation on ENTITIES: LLM event summary Date-F1 0.242 / AR-2 0.040 vs headline 0.142 / 0.009 and first-3-sentences 0.147 / 0.008. — [LLM-TLS PDF](https://aclanthology.org/2024.acl-long.390.pdf)
- LLM-TLS summary prompt: one-shot, "succinctly summarize the most pivotal event linked to the topic keywords", output "date + brief event description". 4.8% of 1,000 summaries factually inconsistent. — [LLM-TLS PDF](https://aclanthology.org/2024.acl-long.390.pdf)
- **Contradicting result:** "Real-time News Story Identification" (arXiv Jul/Aug 2025; 6,400 Slovene articles, 4,028 stories, avg 550 words). k-means AMI on full text: TF-IDF 0.603, MiniLM-L6 0.626, distiluse 0.777, BGE-M3 0.838. On summarized text: TF-IDF 0.650, MiniLM-L6 0.600, distiluse 0.693, BGE-M3 0.780. Authors attribute the drop to omitted critical information and say the summarizer "significantly increases the runtime". The summarizer is described as a Slovene news summarizer (not clearly a general LLM). — [arXiv 2508.08272](https://arxiv.org/html/2508.08272v1)
- Same study, named entities: BGE-M3 text only AMI 0.838; NEs only 0.678; text+NEs 0.791 (but outlier/singleton detection improved 0.720 -> 0.768 with text+NEs). — [arXiv 2508.08272](https://arxiv.org/html/2508.08272v1)
- **LLM text appended, not substituted, helps coreference:** Min et al. (2024) have GPT-4 "elaborate" each event mention (context, expanded entities, approximate dates) and *append* it to the document before a fine-tuned RoBERTa-large encoder: CoNLL F1 ECB+ 85.2 -> 86.7, GVC 84.7 -> 87.4, FCC 71.7 -> 78.7 (over their reproduced baseline). — [arXiv 2406.02148](https://arxiv.org/html/2406.02148v1)
- Viswanathan: LLM keyphrases appended to the text embedding was the best of three LLM roles on 3/5 datasets at the lowest cost (one call per item). — [arXiv 2307.00524](https://arxiv.org/html/2307.00524v1)

### Inferences
- The defensible pattern is "embedding of original text for recall + LLM event line for the judge and as an additional feature", not "embed the summary instead of the article".
- For a per-entity timeline, the LLM-TLS form (keyword = entity, "YYYY-MM-DD: who did what where") is the right summary format; it also produces the timeline's display line for free.
- Cost per 1k articles with a cheap model (my estimate, not from a source): ~1,100 input tokens (prompt + title + first ~500 words of Indonesian) + ~80 output tokens per article -> ~1.1M input + 0.08M output per 1k articles. At the brief's $0.015-0.25 per M tokens that is roughly $0.02-0.30 per 1k articles, i.e. ~$0.05-0.90/day at 3k/day. Project context (CLAUDE.md): the knowledge extractor already makes one DeepSeek call per article for persons/orgs/locations/event_type, so adding an "event line" field to that existing call has near-zero marginal call cost.

### Gaps
- I found no study that measured *pairwise precision* (mixing rate) with vs without LLM event summaries; the LLM-TLS ablation measures timeline quality, the Slovene one AMI.
- No Indonesian-language evidence on summary-based event clustering.

## 4. Event-centric structured extraction and cross-document event coreference with LLMs

### Takeaway
LLMs alone are below fine-tuned small models on cross-document event coreference and, crucially for us, their characteristic error is over-merging: they cluster by the literal meaning of the trigger and fail to separate similar events that differ only in arguments (who/where/when). LLMs are useful as enrichers for a smaller model or as constrained pairwise judges, not as clusterers.

### Cited Findings
- **Min et al., arXiv Jun 2024** (CDECR): GPT-4 few-shot best config CoNLL F1 ECB+ 76.8, GVC 10.2, FCC 6.1 vs supervised RoBERTa-large 85.2 / 84.7 / 71.7 and Held et al. 2021 85.7 / 83.7 / 64.4; zero-shot GPT-4 ECB+ B3 F1 68.3 (mention sentences) vs 64.6 (full context). Low GVC/FCC partly from GPT-4 context/output limits. — [arXiv 2406.02148](https://arxiv.org/html/2406.02148v1)
- **Min et al. stated LLM failure modes:** clusters mostly by literal meaning of mentions and ignores context; struggles to separate similar events differing only in arguments; struggles to link coreferent events with large narrative differences; zero-shot output clusters many unrelated mentions together, hurting precision; longer context degrades performance. — [arXiv 2406.02148](https://arxiv.org/html/2406.02148v1)
- **Zhao, Xue, Min (CoNLL 2023):** GPT-4 zero-shot, on pairs of decontextualized event sentences framed as classification, beat crowd workers by a large margin and was comparable to trained annotators; also found to be overconfident and to force decisions when information is insufficient. — [ACL Anthology 2023.conll-1.38](https://aclanthology.org/2023.conll-1.38) (from search snippet)
- **Ahmed et al. (LREC-COLING 2024), X-AMR:** replaces quadratic pairwise mention comparison with a linear method over cross-document AMR graphs; evaluates GPT-4 zero/few-shot as annotator and documents shortcomings. — [arXiv 2404.08656](https://arxiv.org/html/2404.08656v1) (abstract-level)
- **Ding et al. (NAACL 2024):** fine-tuned CDECR systems over-rely on trigger lexical matching; LLM-in-the-loop counterfactual augmentation on triggers and context gives SOTA on three benchmarks and better out-of-domain robustness. — [arXiv 2404.01921](https://arxiv.org/abs/2404.01921)
- **Nath et al. 2024**: LLM-generated rationales distilled into smaller student coreference models. — [arXiv 2404.03196](https://arxiv.org/html/2404.03196v1) (title/snippet only)

### Inferences
- The owner's worst failure (two events in one cluster) is the documented LLM failure mode when the LLM sees two articles that share a trigger ("Bank Indonesia raises rate") but differ in time/amount. A judge prompt should therefore force argument comparison (actor, action, object, place, date, key number) and answer "different" if any core argument conflicts. This is how "same event" is made checkable rather than a vibe.
- Structured event fields (actor/action/object/date/place/number) extracted once per article are cheap blocking keys and veto rules that need no further LLM call: different dates beyond a window, or different key numbers, can block a merge deterministically.

### Gaps
- No 2025-2026 CDECR results with cheap/open models (DeepSeek/GLM/Qwen class) were found.
- ECB+/GVC/FCC are English; I found nothing on Indonesian event coreference.

## 5. Incremental/online story tracking with LLMs (assign to an existing story or create new)

### Takeaway
The proven online pattern is still single-pass "score new article against stories in a sliding window; join above threshold, else start a new story" (USTORY), with the LLM, where used, as the yes/no judge on retrieved candidates (LLM-TLS). Online clustering without such a judge under-performs offline clustering and both over-splits and fails to merge; thresholds set the trade-off.

### Cited Findings
- LLM-TLS event pipeline: new item -> embed -> top-20 similar items within 24 h -> map to their timelines -> LLM membership check per candidate timeline -> if several say yes, assign to the timeline with the nearest item in time; if none, start a new timeline. RETRIEVAL precision 89.63. — [LLM-TLS PDF](https://aclanthology.org/2024.acl-long.390.pdf)
- USTORY (arXiv 2023): for each new article, a confidence score against existing stories in the current window; assign if above threshold, else a new story. — [arXiv 2304.04099](https://arxiv.org/pdf/2304.04099)
- PromptStream (LREC-COLING 2024): self-supervised story discovery with cloze-style prompting for topic-aware article embeddings. — [ACL Anthology 2024.lrec-main.1157](https://aclanthology.org/2024.lrec-main.1157/)
- Slovene real-time study: online methods AMI DBSTREAM 0.162, +BERTopic 0.398; TextClust 0.172, +BERTopic 0.355, vs offline k-means with BGE-M3 0.838. Online macro-clusters form prematurely (splitting a story) or fail to merge when the threshold is too high. Evaluation started from 10% of articles and added batches of 10 in time order. — [arXiv 2508.08272](https://arxiv.org/html/2508.08272v1)
- k-LLMmeans mini-batch streaming outperforms mini-batch k-means (75.4 vs 67.0 ACC) on StackExchange topic streams. — [arXiv 2502.09667](https://arxiv.org/html/2502.09667v2)

### Inferences
- A nightly batch (not a true stream) lets us avoid most online drift: re-cluster the entity's last N days offline each night, and only let the LLM decide new-vs-existing at the boundary with yesterday's frozen clusters.
- Chaining (A~B, B~C, so A and C merge) is the transitive-closure risk of LLM-TLS's "connected component" clusters. LLM-TLS limits it with the same-date filter; a multi-day timeline needs another limiter, e.g. compare the new article to the cluster's representative event line (or all members) rather than to one nearest neighbour, or use average linkage (project context: SYS-40 already replaced DBSCAN in the newsletter because it chained).

### Gaps
- No 2024-2026 paper reports drift/chaining rates for an LLM-judged online news clusterer; I found no direct measurement of how often LLM-TLS's components chain two events.
- The Slovene paper compared embeddings and a summarizer, not an LLM judge, despite "LLM-based approaches" in some summaries of it.

## 6. Reported failure modes and mitigations

### Takeaway
Reported failures cluster into four kinds: (a) over-merging by surface/trigger similarity, (b) instability across runs when the LLM is asked to cluster many items at once, (c) low accuracy exactly on borderline items, (d) cost or context blow-up from all-pairs or long inputs. The mitigations with evidence are embedding blocking with top-k candidates, time-window filters, short structured inputs, and keeping the LLM to one binary decision per call.

### Cited Findings
- Instability: GPT-4 direct clustering F1 SD 16.08 over 5 trials vs 4.95 for the pairwise pipeline. — [LLM-TLS PDF](https://aclanthology.org/2024.acl-long.390.pdf)
- Over-merging: zero-shot GPT-4 "clusters many unrelated mentions together", hurting precision; cannot separate events differing only in arguments. — [arXiv 2406.02148](https://arxiv.org/html/2406.02148v1)
- Overconfidence / forced decisions on insufficient information. — [CoNLL 2023](https://aclanthology.org/2023.conll-1.38)
- Borderline accuracy 55-57% on low-confidence reassignments (2 of 3 datasets). — [arXiv 2307.00524](https://arxiv.org/html/2307.00524v1)
- Context blow-up: full context worse than mention sentences (B3 64.6 vs 68.3); long multi-document input/output exceeded GPT-4 limits (GVC/FCC collapse). LLMs "suffer with long contexts typical of news corpora" (EpiMine). — [arXiv 2406.02148](https://arxiv.org/html/2406.02148v1); [arXiv 2408.04873](https://arxiv.org/abs/2408.04873)
- Cost blow-up and its fix: GLOBAL all-timelines comparison took 5x the compute of top-20 retrieval for ~0.6 F1. — [LLM-TLS PDF](https://aclanthology.org/2024.acl-long.390.pdf)
- Hallucinated event summaries: 4.8%. — [LLM-TLS PDF](https://aclanthology.org/2024.acl-long.390.pdf)
- Cost scaling: per-item LLM calls scale linearly (authors call it infeasible for very large corpora); k-LLMmeans bounds calls at k x steps. — [arXiv 2307.00524](https://arxiv.org/html/2307.00524v1); [arXiv 2502.09667](https://arxiv.org/html/2502.09667v2)

### Inferences
- Position bias (A-vs-B order changing the verdict) is a known LLM-judge issue but I found no event-clustering paper measuring it; a cheap mitigation is to ask both orders only for pairs that end up as a merge (merges are the costly error), and require both to say "same".
- Caching: event lines and pair verdicts are deterministic inputs for a nightly job; caching verdicts by (article_id_a, article_id_b, prompt version) means each pair is judged once over its life, and the nightly cost is driven only by new articles.

### Gaps
- No paper found that measures position bias or order effects for same-event pairwise judgments.
- No published mixing-rate (pairwise precision) numbers for cheap flash-class models.

## 7. Recommendation: where the LLM should sit, with calls/day for ~3k articles/day

### Takeaway
Put the LLM in two places and keep it out of the clustering algorithm itself: (1) a per-article structured event line (LLM-TLS style, folded into the existing per-article extraction call), and (2) a binary "same event?" judge applied only to embedding-blocked candidate pairs in a borderline similarity band, with "different" as the default on doubt. A third, optional role is one labeller call per new/changed cluster for the timeline headline. Never ask the LLM to cluster a list of articles in one prompt. All three roles fit inside ~$1.5/day.

### Cited Findings
- Pairwise judge with top-N retrieval blocking + time filter: precision 89.63 and 5x cheaper than global comparison. — [LLM-TLS PDF](https://aclanthology.org/2024.acl-long.390.pdf)
- Per-article event summary roughly doubles timeline quality over headline/lead representations (ENTITIES Date-F1 0.142 -> 0.242). — [LLM-TLS PDF](https://aclanthology.org/2024.acl-long.390.pdf)
- Direct LLM clustering: F1 56.65 +- 16.08. — [LLM-TLS PDF](https://aclanthology.org/2024.acl-long.390.pdf)
- Judge accuracy is lowest on the uncertain band (55-57%). — [arXiv 2307.00524](https://arxiv.org/html/2307.00524v1)
- LLM text appended to an encoder's input improves coreference by 1.5-7 CoNLL F1. — [arXiv 2406.02148](https://arxiv.org/html/2406.02148v1)

### Inferences (estimates; none of these numbers is from a source)
- **Stage A, per-article event line (1 call/article, or 0 extra calls if added to the existing extraction call):** 3,000 calls/day; ~3.3M input + ~0.25M output tokens; ~$0.05-0.90/day at the brief's $0.015-0.25/M range. Output JSON: date, actor, action, object, place, key number, one-line "YYYY-MM-DD: who did what" (Indonesian). Gives deterministic veto keys (date window, conflicting numbers/actors) for free.
- **Stage B, blocking (no LLM):** per entity, candidates = same entity, published within a window (e.g. +-3 days), top-k=5-10 by e5-large cosine on title+lead (and/or on the event line). Pairs above a high threshold with no veto auto-merge; below a low threshold auto-split; only the band in between goes to the judge. Thresholds are set on a dev draw of labelled pairs, not guessed.
- **Stage C, borderline judge:** if ~3k articles x ~8 candidates and ~15-25% fall in the band, that is ~3,600-6,000 pair calls/day, each ~350 input tokens (two event lines + titles + instructions) and ~5 output tokens: ~1.3-2.1M input tokens, ~$0.02-0.50/day. Caching by article pair keeps this proportional to new articles only. Ask both A/B orders only on "same" verdicts (~+30-50% calls) to blunt order bias. Prompt forces argument-by-argument comparison and allows "unsure" -> treated as "different".
- **Stage D, cluster membership not by transitive closure:** after pair verdicts, form clusters with average linkage or require a new article to be judged "same" against the cluster's representative event line, so a chain A~B~C cannot silently join two events.
- **Stage E, labeller (optional):** one call per new or changed cluster per night for the key-moment headline; for ~3k articles/day maybe a few hundred to ~1,000 clusters touched; ~0.5-1M tokens, ~$0.01-0.25/day.
- **Total:** roughly 7-10k calls/day and ~5-7M tokens/day, i.e. within ~$1.5/day at the upper end of the stated price range, and well under it at the lower end. The single biggest saving is folding Stage A into the existing per-article extraction call.
- **Where NOT to put the LLM:** whole-list clustering prompts (unstable), k-means-style centroid summarisation (assumes known, small k), open-domain agentic retrieval timelines (CHRONOS/TimelineReasoner; we already own the corpus).
- **How to check the owner's bar:** measure pairwise precision (mixing rate) of Stage C on a labelled dev draw of same-entity pairs from Indonesian portals before and after the judge, with the judge's "unsure" counted as "different"; the literature has no mixing-rate number for flash-class models, so this must be measured locally.

### Gaps
- Token counts for Indonesian text with DeepSeek/GLM tokenizers, the band width, and candidate counts per entity are assumptions; they must be measured on the project's data.
- Prices: I used the per-M-token range given in the brief and did not verify current DeepSeek v4 flash / GLM 5.3 flash price sheets.
- No published head-to-head of cheap flash models vs GPT-4/Llama2-13B as same-event judges was found.

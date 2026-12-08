# Datasets, benchmarks and reported results for entity timelines and news event clustering

Scope note: these notes cover public timeline-summarization (TLS) and news event-clustering benchmarks, the best numbers reported on them, and what the papers learned about date selection, cluster ranking and summaries. The aim is to support an entity "key moments" feature for an Indonesian news aggregator. Numbers were read from the primary PDFs: Ghalandari & Ifrim 2020, Hu et al. 2024, Miranda et al. 2018, Chen et al. 2022 (SemEval Task 8) and Wu et al. 2025 (CHRONOS). Each item is marked where a table had to be reassembled from a garbled PDF-to-text layout, or where a claim rests only on a search snippet or abstract.

## Key question 1: Timeline summarization datasets (size, languages, ground truth, how entity timelines are built)

### Takeaway
The classic TLS benchmarks are small, English-only, and built from editor-written timelines aligned to article collections. **ENTITIES** (Ghalandari & Ifrim 2020) is the closest public analogue to an "entity timeline": 47 people and other entities, CNN Fast Facts timelines, Guardian articles, about 12-year spans and about 23 dates per timeline. Newer datasets from 2024 to 2026 (Open-TLS, TIM, DTELS) are open-domain, LLM-oriented or Chinese. None is Indonesian.

### Cited Findings
**Classic benchmarks (statistics as reported in Ghalandari & Ifrim 2020, Tables 2–3; repeated in Hu et al. 2024, Table 2):**
- **T17 / TimeLine17** (Tran et al. 2013):
  - 9 topics and 19 ground-truth timelines.
  - About 508 articles, about 20,409 sentences and about 124 publication dates per task.
  - About 212 days per task.
  - Each timeline averages l=36 dates with k=2.9 sentences per date (m=108).
  - Date coverage: 81% of ground-truth dates by publication date, 93% by date mentions.
  - [Ghalandari & Ifrim 2020](https://arxiv.org/pdf/2005.10107); [Hu et al. 2024](https://aclanthology.org/2024.acl-long.390.pdf)
- **CRISIS** (Tran et al. 2015):
  - 4 topics and 22 timelines.
  - About 2,310 articles, about 82,761 sentences and about 307 publication dates per task.
  - About 343 days per task.
  - l=29, k=1.3, m=38.
  - Date coverage: 90% by publication date, 96% by mentions.
  - [Ghalandari & Ifrim 2020](https://arxiv.org/pdf/2005.10107)
- **ENTITIES** (Ghalandari & Ifrim 2020):
  - 47 topics and 47 timelines.
  - About 959 articles, about 31,545 sentences and about 600 publication dates per task.
  - About 4,437 days per task (about 12 years).
  - l=23, k=1.2, m=26.
  - Date compression ratio 0.06, against 0.43 for T17.
  - Only 51% of ground-truth dates are covered by publication dates and 65% by mentions.
  - [Ghalandari & Ifrim 2020](https://arxiv.org/pdf/2005.10107)
- How ENTITIES was built:
  - Ground-truth timelines come from **CNN Fast Facts**: all timelines in the "people" category plus a few from other categories.
  - Query keyphrases come from the timeline title. For people, only the last token (the surname) is used, to raise coverage, and the keyphrases were checked by hand.
  - Articles come from the **Guardian API** (articles from 1999 on), by exact query match in the article body. The search window extends the timeline by 10% at each end.
  - Filters applied:
    - drop entries without a full year-month-day;
    - truncate timelines to the article date range;
    - drop entries with no article within ±2 days;
    - keep a topic only if it has at least 5 entries, at least 50% of its dates are textually referenced in the collection, and it has between 100 and 3,000 articles.
  - [Ghalandari & Ifrim 2020](https://arxiv.org/pdf/2005.10107)
- The authors rank **ENTITIES as the hardest dataset**, followed by CRISIS. Across tasks, more articles, more publication dates and a lower date compression ratio correlate with lower AR1-F. In the authors' words, "highly popular topics are harder to summarize". For ENTITIES, the Spearman correlation between #dates and AR1-F is −0.406 for DATEWISE and −0.501 for CLUST. — [Ghalandari & Ifrim 2020](https://arxiv.org/pdf/2005.10107)
- Standard protocol (from Martschat & Markert 2018):
  - one task per ground-truth timeline;
  - the system must output l dates with k sentences each;
  - leave-one-out cross-validation over tasks;
  - articles outside the timeline's date range are removed;
  - headlines are not used.
  - [Ghalandari & Ifrim 2020](https://arxiv.org/pdf/2005.10107)

**Event TLS:**
- **CrisisLTLSum** (Faghihi et al. 2022) is an event-timeline dataset of crisis tweet streams, with clean and noisy tweets for each timeline.
  - Hu et al. could re-hydrate only 772 of the original 1,000 timelines: train 550 timelines / 4,747 tweets, dev 60 / 499, test 162 / 1,431.
  - [Hu et al. 2024](https://aclanthology.org/2024.acl-long.390.pdf)

**LLM-era datasets, 2024–2026:**
- **Open-TLS** (Wu et al., CHRONOS, arXiv Jan 2025):
  - 50 journalist-written timelines from AP, PBS and The Guardian, mostly published after 2020.
  - Topics: politics 25, society 12, economy 5, sports 5, technology 3.
  - Average span about 4,139 days.
  - It is used for *open-domain* TLS: the system must retrieve its own articles.
  - [Wu et al. 2025](https://arxiv.org/html/2501.00888v1)
- **TIM** (arXiv 2506.21616, June 2025) is an open-domain TLS dataset with more than 1,000 news topics and more than 3,000 annotated TLS instances.
  - It reports that general LLMs handle zero-shot summarization and timestamp localization but struggle with topic relevance and topic evolution.
  - Source: search snippet and abstract only; full text not read. [TIM, arXiv 2506.21616](https://arxiv.org/abs/2506.21616)
- **DTELS-Bench** (NAACL 2025; arXiv Nov 2024) targets dynamic-granularity timelines in **Chinese** news: 543 topics, 55,432 articles, 2,858 sources.
  - Its evaluation dimensions are Informativeness, Granular Consistency, Factuality and Coherence.
  - It reports that LLM-based solutions dominate in all dimensions.
  - Source: search snippets; full text not read. [DTELS arXiv](https://arxiv.org/html/2411.09297v1); [NAACL 2025 PDF](https://preview.aclanthology.org/fix-sig-urls/2025.naacl-long.136.pdf)
- **TimelineReasoner: Advancing Timeline Summarization with Large Reasoning Models** (arXiv 2605.12518, May 2026) exists. Only its title was seen. — [arXiv 2605.12518](https://arxiv.org/pdf/2605.12518)

### Inferences
- ENTITIES is structurally close to the product: one entity, years of coverage, and about 23 "key moment" dates out of about 600 publication dates (6% of dates kept). The product's own selection ratio per entity is probably similar, so ENTITIES is the most relevant reference point.
- Ground-truth timelines in these benchmarks reflect what a CNN, BBC or Guardian editor chose to list. They are English and Western-media centred, and they are biographical for people. They do not cover Indonesian entities such as IDX-listed companies or regional officials.
- The ENTITIES filters show a fact that applies to any timeline built from a news archive: a sizeable share of editor-chosen dates have no article in the collection (only 51% of dates are covered by publication date). Recall against any "true" timeline is capped by crawl coverage.

### Gaps
- I did not verify how the ENTITIES, T17 and CRISIS data are distributed today. The likely route is the `complementizer/news-tls` GitHub repository, and Guardian article text may require re-download under API terms. The repository was not fetched.
- The language, licence and full statistics of Open-TLS and TIM were not confirmed, and the full TIM and DTELS papers were not read.
- TimelineReasoner's content and results are unknown.
- CrisisLTL and other datasets named in the brief were not found beyond CrisisLTLSum.

## Key question 2: Reported results (Date-F1, alignment ROUGE), CLUST vs LLM-based TLS, and lessons on ranking and date selection

### Takeaway
On ENTITIES, the best published numbers are low in absolute terms:
- Pre-LLM state of the art (DATEWISE, 2020): AR1-F 0.057, Date-F1 0.205.
- LLM-TLS (Llama2-13B, 2024): AR-1 0.091 and Date-F1 0.242, or 0.099 / 0.254 in its hybrid variant.
- Date oracle: Date-F1 0.757; full oracle AR1-F 0.232.

Clustering-based TLS (CLUST) lost to date-wise methods before LLMs. Event-clustering with an LLM same-event judge and cluster ranking by size (LLM-TLS) now leads, most clearly on long-range topics. Date selection and summarization are separate bottlenecks.

### Cited Findings
**Ghalandari & Ifrim 2020, Table 4: AR1-F / AR2-F / Date-F1.**
The table was reassembled from a scrambled PDF-to-text layout. The row order was checked against the text and against Hu et al.'s Table 5, which repeats the baseline rows.

| Method | T17 | CRISIS | ENTITIES |
|---|---|---|---|
| Text oracle | 0.198 / 0.073 / 0.541 | 0.136 / 0.052 / 0.297 | 0.069 / 0.023 / 0.20 |
| Date oracle | 0.179 / 0.057 / 0.926 | 0.202 / 0.063 / 0.974 | 0.17 / 0.047 / 0.757 |
| Full oracle | 0.312 / 0.128 / 0.926 | 0.367 / 0.15 / 0.974 | 0.232 / 0.075 / 0.757 |
| CHIEU2004 | 0.066 / 0.019 / 0.251 | 0.052 / 0.012 / 0.142 | 0.036 / 0.01 / 0.102 |
| MARTSCHAT2018 | 0.105 / 0.03 / 0.544 | 0.075 / 0.016 / 0.281 | 0.042 / 0.009 / 0.167 |
| TRAN2013 | 0.094 / 0.022 / 0.517 | 0.054 / 0.011 / 0.289 | 0.042 / 0.012 / 0.184 |
| PUBCOUNT | 0.105 / 0.027 / 0.481 | 0.067 / 0.012 / 0.233 | 0.033 / 0.009 / 0.107 |
| **DATEWISE** | **0.12 / 0.035 / 0.544** | **0.089 / 0.026 / 0.295** | **0.057 / 0.017 / 0.205** |
| CLUST | 0.082 / 0.020 / 0.407 | 0.061 / 0.013 / 0.226 | 0.051 / 0.015 / 0.174 |
| DATEWISE (titles only) | – | 0.072 / 0.016 / 0.287 | 0.057 / 0.017 / 0.194 |

Source: [Ghalandari & Ifrim 2020](https://arxiv.org/pdf/2005.10107)

**What Ghalandari & Ifrim found:**
- How each method works:
  - **CLUST**: TF-IDF article graph with edges only between articles at most 1 day apart, then Markov clustering, then a cluster date (the date most often mentioned in the cluster), cluster ranking, and a CENTROID-OPT summary of k sentences.
  - **One event per day**: a cluster is skipped if its date is already used by a higher-ranked cluster. This worked better than allowing several summaries per day.
  - **DATEWISE**: supervised date ranking, then candidate sentences (PM-MEAN: sentences published on d to d+2 combined with sentences that mention d, through a shared date vector), then a CENTROID-OPT summary.
  - [Ghalandari & Ifrim 2020](https://arxiv.org/pdf/2005.10107)
- **Cluster ranking** (Appendix Table 7, AR1-F):
  - SIZE: 0.08 / 0.06 / 0.048 (T17 / CRISIS / ENTITIES).
  - DATEMENTIONCOUNT: 0.081 / 0.061 / 0.051.
  - REGRESSION (dates): 0.08 / 0.055 / 0.045.
  - REGRESSION (ROUGE): 0.082 / 0.055 / 0.048.
  - Date-F1 for the four rankers falls in roughly 0.41–0.46 / 0.22–0.24 / 0.15–0.16. The exact row mapping of the Date-F1 rows was garbled in extraction.
  - The authors conclude that ranking by DATEMENTIONCOUNT works best and beats the supervised rankers, "showing that predicting the suitability of clusters for timelines is difficult".
  - [Ghalandari & Ifrim 2020](https://arxiv.org/pdf/2005.10107)
- **Date selection** (Appendix Table 6, Date-F1, T17 / CRISIS / ENTITIES):
  - PubCount: 0.49 / 0.243 / 0.135.
  - MentionCount: 0.528 / 0.295 / 0.159.
  - Tran2013 regression: 0.535 / 0.297 / 0.191.
  - Tran2013 classifier: 0.541 / 0.295 / 0.172.
  - Counting date *mentions* beats counting publications, and the supervised selectors are only slightly better than MentionCount.
  - [Ghalandari & Ifrim 2020](https://arxiv.org/pdf/2005.10107)
- **Date selection and summarization are separate bottlenecks.** DATEWISE's Date-F1 is "close to other methods, and not always better", so its ROUGE advantage comes from candidate selection and summarization. Even with perfect dates (date oracle), the summarizer reaches only AR1-F 0.17 on ENTITIES against the full oracle's 0.232. — [Ghalandari & Ifrim 2020](https://arxiv.org/pdf/2005.10107)
- **Granularity.** On T17 and CRISIS, CLUST "often merges articles from close dates together that would belong to separate events on ground-truth timelines". This suggests the right cluster granularity depends on the task. CLUST beat MARTSCHAT2018 only on ENTITIES, the long-range entity dataset. — [Ghalandari & Ifrim 2020](https://arxiv.org/pdf/2005.10107)
- **Adjacent-date redundancy** (Table 5: share of chronologically consecutive date pairs exactly one day apart):

  | Timelines | T17 | CRISIS | ENTITIES |
  |---|---|---|---|
  | Ground truth | 0.45 | 0.18 | 0.03 |
  | DATEWISE | 0.62 | 0.52 | 0.30 |
  | CLUST | 0.25 | 0.06 | 0.05 |

  - Forcing DATEWISE to skip adjacent dates *lowered* every metric. In the authors' words, "high redundancy is a safer strategy for optimizing TLS metrics", and they "advise to use automated evaluation metrics for TLS with care and to conduct qualitative analysis and user studies".
  - [Ghalandari & Ifrim 2020](https://arxiv.org/pdf/2005.10107)
- **Titles.** Summarizing dates from article titles only raises AR precision at the cost of recall. AR-F is unchanged on ENTITIES (0.057) and lower on CRISIS. — [Ghalandari & Ifrim 2020](https://arxiv.org/pdf/2005.10107)
- **Subjectivity.** The authors attribute part of the low scores to editors' subjective choices of which events to include. This is "amplified" by the two-stage nature of TLS, and by article collections that miss some events. — [Ghalandari & Ifrim 2020](https://arxiv.org/pdf/2005.10107)

**Hu, Moon & Ng 2024 (ACL), LLM-TLS, Table 5: AR-1 / AR-2 / Date-F1.**
Also reassembled from the PDF layout; the baseline rows match Ghalandari's.

| Method | T17 | CRISIS | ENTITIES |
|---|---|---|---|
| MARTSCHAT | 0.105 / 0.030 / 0.544 | 0.075 / 0.016 / 0.281 | 0.042 / 0.009 / 0.167 |
| DATEWISE | 0.120 / 0.035 / 0.544 | 0.089 / 0.026 / 0.295 | 0.057 / 0.017 / 0.205 |
| SDF (La Quatra 2021) | 0.120 / 0.035 / 0.553 | 0.086 / 0.018 / 0.302 | 0.051 / 0.014 / 0.197 |
| CLUST | 0.082 / 0.020 / 0.407 | 0.061 / 0.013 / 0.226 | 0.051 / 0.015 / 0.174 |
| EGC (Li et al. 2021) | 0.103 / 0.024 / 0.550 | 0.079 / 0.015 / 0.291 | – |
| LLM-TLS | 0.118 / 0.036 / 0.528 | 0.112 / 0.032 / 0.329 | 0.091 / 0.040 / 0.242 |
| **LLM-TLS hybrid** | **0.125 / 0.041 / 0.558** | 0.111 / 0.031 / **0.337** | **0.099 / 0.043 / 0.254** |

Source: [Hu et al. 2024](https://aclanthology.org/2024.acl-long.390.pdf); code at [github.com/nusnlp/LLM-TLS](https://github.com/nusnlp/LLM-TLS)

**How LLM-TLS works (topic TLS):**
- For each incoming article, a one-shot prompt writes a dated, query-focused event summary such as "2002-07-17: Apple CEO Steve Jobs announces the iPod…".
- The summary is embedded with GTE-large, and the top N most similar event summaries are retrieved from a vector database.
- A few-shot LLM (Llama2-13B) answers pairwise "same event?" questions, under a heuristic that candidates must share the same date. A "yes" adds an edge, and connected components become events.
- **Clusters are ranked by connected-node count** (a proxy for size and prominence). The top l clusters are summarized with TextRank over GTE embeddings and sorted chronologically.
- In the hybrid variant, HeidelTime-tagged sentences are also added as candidate events.
- [Hu et al. 2024](https://aclanthology.org/2024.acl-long.390.pdf)

**What Hu et al. found:**
- **Ablation on ENTITIES** (Table 6, AR-1 / AR-2 / Date-F1), using a simple summary of each article in place of the LLM event summary:
  - headline: about 0.038 / 0.009 / 0.142;
  - first sentence: about 0.040 / 0.011 / 0.134;
  - first 3 sentences: about 0.032 / 0.008 / 0.147;
  - LLM event summary: 0.091 / 0.040 / 0.242.
  - The mapping of the first three rows was partly garbled in extraction, but all three are far below the LLM summary.
  - The LLM's query-focused event summarization step "significantly enhances performance". Changing N (the number of retrieved neighbours) did not materially change results.
  - [Hu et al. 2024](https://aclanthology.org/2024.acl-long.390.pdf)
- **Long-range topics** (Figure 3, ENTITIES): DATEWISE and LLM-TLS are similar below 200 publication dates. LLM-TLS is better between 200 and 1,000, and DATEWISE degrades more beyond 1,000. The authors argue that prioritizing milestone events suits long-range topic TLS. — [Hu et al. 2024](https://aclanthology.org/2024.acl-long.390.pdf)
- **Event TLS on CrisisLTLSum** (incremental tweet clustering):
  - Retrieval mode (top-20 neighbours, fine-tuned Llama2-13B membership classifier, 24-hour window): P 89.63 / R 79.74 / F1 81.94, in about 7 minutes.
  - Global mode: P 87.27 / R 82.10 / F1 82.54, in about 35 minutes.
  - Prompting GPT-4 directly to cluster sampled timelines averaged F1 56.65 (SD 16.08), against 87.26 (SD 4.95) for LLM-TLS.
  - [Hu et al. 2024](https://aclanthology.org/2024.acl-long.390.pdf)
- **CHRONOS** (Wu et al. 2025), retrieval-based TLS through iterative self-questioning:
  - CRISIS: 0.108 / 0.045 / 0.323, against LLM-TLS 0.112 / 0.036 / 0.329.
  - T17: 0.116 / 0.042 / 0.522.
  - Open-TLS (GPT-4o): CHRONOS 0.121 / 0.051 / 0.343, against direct prompting at 0.093 / 0.036 / 0.263.
  - Its merge step favours dates supported by more events.
  - It took 24 minutes on CRISIS against 7 h 12 min for LLM-TLS.
  - [Wu et al. 2025](https://arxiv.org/html/2501.00888v1)

### Inferences
- **What "good" looks like on ENTITIES:**
  - Date-F1 around 0.20–0.25 and AR-1 around 0.06–0.10 are state of the art.
  - Date-F1 0.76 is the date oracle (capped by coverage), and AR1-F 0.23 is the full oracle.
  - A team scoring its own Indonesian entity timelines against editor timelines should expect numbers in this range, not anywhere near 0.8.
- Both strong systems use some form of size or support ranking: DATEMENTIONCOUNT (how often the cluster's date is mentioned), node count in LLM-TLS, and multi-event support in CHRONOS. Supervised cluster-importance regressors did not beat these simple counts in 2020. The product's "rank by number of articles and sources" is consistent with the literature, and adding how often the moment's date is mentioned is a cheap signal the literature found useful.
- "One event per day" plus a cluster-level date (rather than date-wise selection) avoids the adjacent-date redundancy that ROUGE metrics reward but readers do not want. Ground-truth entity timelines have almost no consecutive-day dates (0.03 on ENTITIES).
- Hu et al.'s ablation suggests that a short LLM-written, entity-focused event description per article is worth more than headline or lead-sentence representations, both for clustering and for the timeline text. The product's LLM-generated labels follow this direction.
- Same-event decisions need a temporal guard: the date-equality heuristic in LLM-TLS, the 24-hour window for tweets, and the 1-day edge constraint in CLUST. Without one, coarse clusters merge separate events on nearby dates, which is CLUST's failure on T17 and CRISIS.

### Gaps
- No paper found reports human or reader-preference evaluation of entity timelines comparing CLUST and LLM-TLS. All comparisons rest on ROUGE and Date-F1.
- I did not verify whether newer work (2025–2026, e.g. TimelineReasoner or TIM's model) beats LLM-TLS hybrid on ENTITIES.

## Key question 3: News event clustering datasets (Miranda 2018, MINER, multilingual/Asian/Indonesian) and reported numbers

### Takeaway
The standard multilingual stream-clustering benchmark is Miranda et al. 2018, with English, German and Spanish data built on Rupnik et al. 2016. Its strong systems report pairwise F1 of about 94–97 monolingually and 84 crosslingually (English pivot). Timestamps add large recall gains. I found **no public Indonesian news event-clustering or TDT benchmark with gold cluster labels**. The Indonesian resources found are raw corpora or small event-extraction sets.

### Cited Findings
- **Miranda et al. 2018 (EMNLP), "Multilingual Clustering of Streaming News":**
  - Data: built on the Rupnik et al. 2016 cluster-linking data, re-annotated with monolingual and crosslingual cluster labels.
  - Test split: English 8,726 documents in 222 clusters (about 39 documents per cluster), German 2,101 in 118, Spanish 2,177 in 149.
  - Training split: English 12,233 documents in 593 clusters, German 4,043 in 377, Spanish 4,527 in 416.
  - Metric: pairwise P/R/F1. The paper does not report BCubed.
  - [Miranda et al. 2018](https://arxiv.org/html/1809.00540)
- Miranda results on the test set (F1 / P / R):
  - English: TF-IDF tokens, lemmas and entities 92.7 / 92.9 / 92.5; adding timestamps 94.1 / 98.2 / 90.3.
  - German with timestamps: 97.1 / 99.9 / 94.5.
  - Spanish with timestamps: 94.2 / 97.0 / 91.6.
  - CluStream baseline: English 79.0, German 89.7, Spanish 78.1.
  - Crosslingual: English pivot F1 84.0 (P 83.0 / R 85.0), against a global threshold at F1 72.7.
  - Timestamp features alone give English F1 61.1 (recall 97.6). Learned thresholds (SVM-merge) beat grid-searched thresholds, 94.1 against 82.8 F1.
  - Crosslingual *embeddings* used for monolingual clustering gave only 74.8 English F1, worse than bag-of-words.
  - [Miranda et al. 2018](https://arxiv.org/html/1809.00540)
- A follow-up, "Batch Clustering for Multilingual News Streaming" (arXiv 2004.08123), reports BCubed P/R/F1 on the same data. It claims gains over Miranda on German and Spanish, for example +1.51 F1 and +1.08 BCubed F1 on German. Source: search snippet; exact numbers not extracted. — [arXiv 2004.08123](https://arxiv.org/pdf/2004.08123)
- **Indonesian resources found:**
  - **Event Geoparsing Indonesian News Dataset** (IEEE DataPort): 926 manually annotated, event-extracted sentences on floods, earthquakes, fires and accidents, from detik.com, kompas.com and cnnindonesia.com. It is an extraction and geoparsing corpus, not a clustering benchmark, and needs a login. [IEEE DataPort](https://ieee-dataport.org/open-access/event-geoparsing-indonesian-news-dataset)
  - A JOIV 2021 evolving-clustering study on Indonesian online news: 3,000 news items and 388 automatically generated "predefined" clusters, with a reported 88% cluster accuracy. It has no independent gold labels. [JOIV 2021 via DOAJ](https://doaj.org/article/78e1ca76a92c4c5c8bb985363511e403)
  - Indonesian News Corpus (Mendeley Data, 2018): 150,466 unlabelled articles from Indonesian news sites, research-use licence. [Mendeley Data](https://data.mendeley.com/datasets/2zpbjs22k3/1)
  - Other Indonesian items are event/non-event classification of COVID news titles ([Zenodo 2023](https://zenodo.org/records/7456206)) and a gated 2015 ROOTS news crawl ([Hugging Face](https://huggingface.co/datasets/bigscience-data/roots_id_indonesian_news_corpus)). Neither has same-event labels.

### Inferences
- The 94–97 pairwise F1 figures come from a setting with large, well-separated story clusters (about 15–39 documents each) in European languages. They overstate what to expect from entity-centric "moment" clustering, where clusters are small and many stories about the same entity are near-duplicates in topic but different events.
- Miranda's timestamp result (TF-IDF plus a time-decay feature, σ = 72 h) supports adding an explicit temporal term to any same-moment decision, rather than relying on embeddings alone.
- Without an Indonesian gold clustering set, the realistic route is a small in-house labelled set drawn from the product's own crawl (Kompas, Detik, CNN Indonesia and others), or LLM-judged pairs validated by the project's judge panel.

### Gaps
- **MINER** was not researched: no search was done, so its contents and numbers are unknown.
- GDELT-derived event clustering sets, and SBERT-era results on the Miranda data (e.g. dense-embedding systems from 2019–2023), were not collected.
- No Indonesian TDT corpus was found. This may mean none is public, or that one exists only in Indonesian-language venues that were not searched (e.g. SINTA-indexed journals).

## Key question 4: LLM-era work on event-centric and entity timelines (2023–2026), incremental generation, LLM-as-judge

### Takeaway
The LLM-era pattern is incremental and event-first: summarize each article into a dated event, retrieve its neighbours, let an LLM judge same-event, rank clusters by support, then summarize (LLM-TLS 2024). Retrieval-driven open-domain variants followed (CHRONOS and TIM, 2025). Evaluation is still mostly ROUGE and Date-F1. Rubric-based LLM evaluation appears in DTELS (2025), and general work on LLM judges for summaries warns of position and self-preference bias. I found no established, validated LLM-as-judge protocol specifically for entity timelines.

### Cited Findings
- LLM-TLS:
  - It frames TLS as a streaming problem: an "evolving event graph" with LLMs acting as pseudo-oracles for pairwise "same event?" queries, in the manner of crowdsourced clustering.
  - The same pipeline serves both event timelines (tweets) and topic timelines (news).
  - Its stated motivation: "for a broad topic where many events can occur within a single day, previous date selection methods struggle", so it prioritizes milestone *events* over dates.
  - [Hu et al. 2024](https://aclanthology.org/2024.acl-long.390.pdf)
- LLM-TLS cost and stability:
  - Retrieval-mode clustering cut processing time by about 80% against comparing with every timeline (7 against 35 minutes) at about the same F1.
  - Direct GPT-4 clustering was unstable (SD 16 F1 points across trials).
  - [Hu et al. 2024](https://aclanthology.org/2024.acl-long.390.pdf)
- CHRONOS (open-domain): iterative self-questioning retrieval.
  - Rewritten, focused queries help, and relevant few-shot examples beat random ones.
  - About 30 documents per round works better than 20, with gains plateauing at 40.
  - More rounds help and then hurt, because merging many articles into one coherent timeline gets harder.
  - Evaluation uses only ROUGE (Concat, Agree, Align) and Date-F1, with no LLM judge.
  - [Wu et al. 2025](https://arxiv.org/html/2501.00888v1)
- TIM (2025): general LLMs struggle with *topic relevance* and *topic evolution* even when summarization and timestamping are fine. Source: abstract and snippet only. — [TIM](https://arxiv.org/abs/2506.21616)
- DTELS (NAACL 2025) evaluates timelines on Informativeness, Granular Consistency, Factuality and Coherence, and reports that LLM-based solutions dominate. Source: snippet; whether the dimensions are scored by an LLM was not confirmed. — [DTELS](https://arxiv.org/html/2411.09297v1)
- General summarization-judge caveats, both from search snippets only:
  - An EMNLP 2026 paper ("Summarization Is Not Dead Yet") pairs human assessment with bias-mitigated LLM-as-judge protocols. It notes position and self-preference bias, and reports that LLM summaries still contain hallucinations. [EMNLP 2026](https://aclanthology.org/2026.emnlp-main.402.pdf)
  - NarrativeFactScore (EMNLP 2025) argues that plain LLM judges miss factual errors about relationships in narrative summaries and proposes knowledge-graph-backed, per-claim checks. [EMNLP 2025](https://aclanthology.org/2025.emnlp-main.1204/)

### Inferences
- The product's design (per-entity article set, event clustering, LLM labels) matches LLM-TLS. The main levers that paper validates are:
  - an entity-focused event summary per article;
  - kNN retrieval plus an LLM same-event check under a date guard;
  - ranking clusters by support.
- A cheaper variant that fits the existing stack is embedding similarity for candidate edges with an LLM check only near the threshold. This variant is not tested in these papers.
- For evaluating moment labels, a factuality check per claim against the cluster's articles (the NarrativeFactScore direction) fits better than a holistic judge score, given the documented judge biases.

### Gaps
- I found no paper that evaluates *entity* timelines with an LLM judge calibrated against humans, and no reported judge–human agreement for timeline quality.
- Incremental-update quality (stability of moments as new articles arrive) is not measured by any benchmark found.

## Key question 5: Is SemEval-2022 Task 8 usable to test whether an embedding separates same-event from different-event pairs? Does it include Indonesian?

### Takeaway
It is usable as a sanity check of same-story separation, but it does **not include Indonesian**. Its 10 languages are English, Spanish, Russian, German, French, Arabic, Italian, Turkish, Polish and Mandarin Chinese. It is "same substantive news story" similarity on a 4-point scale with good human agreement (α = 0.77). It measures story sameness, not necessarily event-level granularity, and the article text must be re-fetched.

### Cited Findings
- About 10,000 article pairs across 18 language combinations:
  - 4,918 labelled training pairs and 4,902 evaluation pairs;
  - 8 language combinations in training and 18 in evaluation, three of the test languages absent from training.
  - [Chen et al. 2022](https://aclanthology.org/2022.semeval-1.155.pdf)
- Languages: articles from Jan 1 to Jun 30, 2020, collected through Media Cloud in English, Spanish, Russian, German, French, Arabic, Italian, Turkish, Polish and Mandarin Chinese. **No Indonesian.** — [Chen et al. 2022](https://aclanthology.org/2022.semeval-1.155.pdf)
- Seven dimensions: GEO, ENT, TIME, NAR, OVERALL, STYLE and TONE.
  - OVERALL asks whether the two articles cover "the same substantive news story? (excluding style, framing, and tone)".
  - Each dimension uses a 4-point Likert scale from "Very Dissimilar" to "Very Similar", coded 4 to 1, with an "Other" option for duplicates or unavailable pages.
  - [Chen et al. 2022](https://aclanthology.org/2022.semeval-1.155.pdf)
- Inter-annotator agreement on OVERALL is Krippendorff's α 0.77. The top 5 annotators reach 0.85–0.88 and the bottom 5 reach 0.73–0.80. — [Chen et al. 2022](https://aclanthology.org/2022.semeval-1.155.pdf)
- Pair sampling biases the data towards hard pairs:
  - monolingual pairs are chosen by high named-entity Jaccard;
  - crosslingual pairs by high Wikidata-concept Jaccard;
  - later sampling versions used a time window of a few days and a classifier;
  - near-duplicates are removed (shared sentences of 40 or more characters, or high text Jaccard);
  - URLs containing "sport" are dropped.
  - [Chen et al. 2022](https://aclanthology.org/2022.semeval-1.155.pdf)
- Scoring and results: systems are ranked by Pearson's r against the gold OVERALL score, and the best reached 0.818 across languages. The authors say human annotators can reach higher correlations. — [Chen et al. 2022](https://aclanthology.org/2022.semeval-1.155.pdf); [Zenodo record](https://zenodo.org/records/6507872)
- Data access: labels are on Zenodo. Most annotated pages' full text is in an Internet Archive special collection, and the organizers released a Python package to crawl and process the pages. — [Chen et al. 2022](https://aclanthology.org/2022.semeval-1.155.pdf)
- Some top systems enriched transformers with entities, for example GateNLP-UShef's "Entity-Enriched Siamese Transformer". — [GateNLP-UShef, arXiv 2205.15812](https://arxiv.org/pdf/2205.15812)

### Inferences
- For a multilingual encoder (the project uses multilingual MiniLM and multilingual-e5-large), the English and other-language pairs can test whether cosine similarity ranks "same story" above "different story". Possible measures are Pearson or Spearman against OVERALL, or AUC after binarizing (e.g. ≤ 2 as same story).
- This tests the encoder's general story-sameness signal, not Indonesian performance. Treat it as a coarse filter for choosing an encoder, not as the decision.
- Because pairs were sampled for high entity overlap, the set is close to the hard case for entity timelines: same entities, possibly different events. TIME and ENT similarity are labelled separately, so the evaluation can be restricted to pairs with high ENT similarity, to isolate "same entity, different event".
- The 0.818 Pearson figure comes from fine-tuned cross-encoder-style systems. A plain bi-encoder cosine will be lower, and no bi-encoder-only reference number was captured.

### Gaps
- The exact binarization conventions, per-language results, the winning team's architecture and baseline numbers were not extracted.
- The current availability of the Internet Archive copies was not checked.

## Key question 6: Practical recommendations — which public data to use offline, and which numbers to treat as reference points

### Takeaway
No public dataset matches the product (Indonesian, entity-centric key moments), so public data can only serve as English or multilingual sanity checks:
- ENTITIES for timeline date selection and moment ranking;
- SemEval-2022 Task 8 for encoder story-similarity;
- Miranda 2018 for stream clustering.

Method selection for Indonesian has to rest on an in-house labelled or judge-validated set.

### Cited Findings
Reference numbers (all from the sources above):
- **ENTITIES:**
  - Date-F1: CLUST 0.174, DATEWISE 0.205, LLM-TLS 0.242, LLM-TLS hybrid 0.254, date oracle 0.757.
  - AR-1: CLUST 0.051, DATEWISE 0.057, LLM-TLS hybrid 0.099, full oracle 0.232.
  - Simple date selector MentionCount reaches Date-F1 0.159, against PubCount 0.135.
  - [Ghalandari & Ifrim 2020](https://arxiv.org/pdf/2005.10107); [Hu et al. 2024](https://aclanthology.org/2024.acl-long.390.pdf)
- **Adjacent-date share** in ENTITIES ground truth is 0.03, a target for redundancy in generated timelines. — [Ghalandari & Ifrim 2020](https://arxiv.org/pdf/2005.10107)
- **CrisisLTLSum event clustering:** F1 about 82 (LLM-TLS). — [Hu et al. 2024](https://aclanthology.org/2024.acl-long.390.pdf)
- **Miranda stream clustering:** monolingual pairwise F1 94–97, crosslingual 84 (English pivot). — [Miranda et al. 2018](https://arxiv.org/html/1809.00540)
- **SemEval-2022 Task 8:** best Pearson 0.818 on OVERALL; human α 0.77. — [Chen et al. 2022](https://aclanthology.org/2022.semeval-1.155.pdf)

### Inferences
1. **Do not pick a method on ROUGE or Date-F1 alone.** The source paper shows these metrics reward redundant adjacent dates, and that ranking by size and ranking by date mentions are within about 0.003 AR1-F of each other. Use them only as a regression check that the clustering and ranking code reproduces CLUST- or LLM-TLS-level behaviour on ENTITIES before it is ported to Indonesian.
2. **Encoder selection:** run the candidate multilingual encoders on SemEval-2022 Task 8 OVERALL (AUC or Spearman, ideally restricted to high-ENT pairs). Then confirm on a small Indonesian same-event / different-event pair set drawn from the crawl, since Indonesian is absent.
3. **Design choices with literature support:**
   - an entity-focused short event description per article (Hu et al. ablation);
   - a same-moment decision combining similarity with a temporal guard (Miranda timestamps; the LLM-TLS date heuristic; the CLUST 1-day edge);
   - one moment per day per entity (CLUST);
   - ranking by support (article and source count, plus how often the moment's date is mentioned);
   - LLM labels checked claim by claim against the cluster's articles.
4. **Expectations:** if Indonesian entity timelines are scored against an external "true" timeline (e.g. Wikipedia or an editor list), Date-F1 near 0.2–0.3 would be in line with the state of the art on ENTITIES. Coverage limits (51% of ENTITIES dates had an article) will cap recall well below 1.

### Gaps
- The cost to obtain ENTITIES today (Guardian API terms, repository download) was not verified.
- I found no validated Indonesian timeline ground truth, and no study measuring whether ENTITIES-style method rankings carry over to non-English news.

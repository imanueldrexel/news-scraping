# Count independent reports, then gate moment purity

The research supports four decisions. First, rank a person's or organisation's key moments by **how many independent outlets covered them**, not by raw article count. Correct that count with an entity-relative burst term and a "did later coverage refer back to this date?" term, then select with absolute floors, one moment per day and top-k per period. Second, ship-gate only the two precision properties the owner named. **Moment purity** (one event per cluster) needs a one-sided 95% Wilson lower bound ≥ 0.90 on 100 sampled non-singleton moments with at most 5 judge failures. **Label faithfulness** needs a bound ≥ 0.95 on 118 labels with at most 2 failures. Fragmentation, salience coverage and pairwise precision are reported, not gated. Third, cluster one entity's articles with a **batch, windowed, precision-first pipeline**: collapse syndicated copies, then score article pairs with four signals (MiniLM lead cosine, title TF-IDF with the entity's own names removed, overlap of the *other* entities, and a time term), run average-linkage clustering at a strict cut, and send only borderline merges to an LLM "same event?" check. The literature is clear on one point: **dense embeddings alone are the weakest event signal**, and the newsletter's current 0.70-cosine cut would merge same-day events for a prolific entity. Fourth, **no Indonesian event-clustering or timeline benchmark with gold labels exists**. The closest English analogue, ENTITIES, has state-of-the-art Date-F1 of only about 0.25, so public data is useful only for sanity checks, and every number below must be measured on development draws before a build ticket fixes it. The literature establishes the mechanisms. Nearly all numeric defaults in this report are proposals.

## Every real ranker counts independent reports, then adds one correction

No production or research system found uses an exotic salience score. Every one ranks clusters by a count of coverage and adds one correction.

- **Google News (patents).** Five additive components: recency (a step function over age bins: under 60 minutes ×24, over 24 hours ×−1), source quality, the number of **canonical, non-duplicate documents**, the number of sub-clusters as a diversity measure, and topical importance. Cross-source identical copies collapse to the earliest-published version ([US7568148B1](https://patents.google.com/patent/US7568148)). These are 2002–2018 patent claims, not documented current behaviour ([Justia](https://patents.justia.com/patent/10095752)).
- **GDELT.** Exposes `NumMentions`, `NumArticles` and `NumSources` as importance proxies. It warns that the universe of documents varies over time, so each count "should be normalized by the average or other measure of the universe" ([GDELT Event Codebook V2.0](http://data.gdeltproject.org/documentation/GDELT-Event_Codebook-V2.0.pdf)).
- **Event Registry.** Exposes a minimum-coverage floor (`minArticlesInEvent`), sorts events by size, and flags duplicates for removal ([Leban et al. 2014](https://archives.iw3c2.org/www2014/proceedings/companion/p107.pdf); [Events API profile](https://apis.io/apis/event-registry/event-registry-events-api/)).

The only head-to-head measurement of count types points the same way. In Petrović et al.'s first-story-detection work, ranking threads by **unique users** (AP 24.5) slightly beat thread size (24.1), and neither was significantly better than random (16.5). **Gating out low-entropy threads (H < 3.5) and then ranking by unique users raised AP to 34.0** (p ≤ 0.01) ([Petrović et al. 2010](https://aclanthology.org/N10-1021.pdf)).

The timeline-summarisation (TLS) literature supplies the second key signal. Ghalandari & Ifrim found that ranking clusters by **how often the rest of the collection mentions the cluster's date** (DATEMENTIONCOUNT) beat raw cluster size. It also beat a supervised regressor over size, span and date counts, "showing that predicting the suitability of clusters for timelines is difficult." They also found that skipping any cluster whose date is already used, which gives **one event per day**, worked better than allowing several per day ([Ghalandari & Ifrim 2020](https://arxiv.org/abs/2005.10107)). Martschat & Markert likewise added a date-reference term *unweighted* to their objective and raised date-selection F1 from 0.482 to 0.517 on timeline17 and from 0.180 to 0.248 on crisis ([Martschat & Markert 2018](https://ar5iv.arxiv.org/html/1810.07949)).

The lesson for design is that simple counts plus a gate beat tuned combinations. Supervised weightings never beat the best single count in these studies.

### Kleinberg's binomial burst handles presidents and rare entities with one formula

For velocity, Kleinberg's batched two-state automaton fits daily news counts directly. Batch t has d_t total documents, of which r_t mention the entity. The base state expects the entity's overall share p0. The burst state expects s·p0. Each day costs the binomial negative log-likelihood, and a burst's **weight** is the summed log-likelihood improvement of the burst state over the base. The documented defaults are **s = 2 and γ = 1** ([Kleinberg 2002](https://www.cs.cornell.edu/home/kleinber/bhs.pdf)).

Two properties make it the right choice here. Using total daily corpus volume as d_t cancels weekday dips and crawl outages, which is exactly GDELT's normalisation advice. Defining p0 as the entity's own share makes the burst **relative to that entity**, so a president's routine 300-article day does not look like news. Rolling z-scores, as in Buntain et al.'s RawBurst over k = 10 previous windows, are the simplest baseline ([Buntain et al.](https://ar5iv.labs.arxiv.org/html/1508.00488)). For rare entities they break down: with a near-zero standard deviation, a single article sends z toward infinity.

Two further problems need fixes that come from standard practice rather than a news source. Rare entities have degenerate baselines, so the baseline is shrunk toward a global prior with a pseudo-count. Prolific entities are over-dispersed, so where a plain tail test is used instead of Kleinberg's ratio, it should be negative-binomial rather than Poisson. Otherwise every busy presidential day scores as surprising.

### The proposed salience formula (every constant is a default to measure)

The score below is assembled from the cited mechanisms: canonical counts, distinct contributors gated by entropy, a binomial burst against the entity's own share of daily volume, date references, a coverage floor, and one cluster per date. **None of the numeric constants comes from a published news-salience system.**

```text
For entity e, cluster c, corpus volume d_t per day:

1. Collapse near-duplicates inside c; earliest copy is canonical.  n_o = canonical articles from outlet o
2. Volume          V      = Σ_o min(n_o, 3)                          # one outlet adds at most 3
3. Diversity       D_eff  = exp(−Σ_o p_o ln p_o),  p_o = n_o / Σ n_o # effective number of outlets
                   F_div  = D_eff / (D_eff + 1)                      # 1 outlet → 0.5, 3 → 0.75, 9 → 0.9
4. Burst           p̂_e    = (r_e,28d + α·p_global) / (D_28d + α)     # trailing 28 d, excl. cluster ±1 d; α = 2,000 docs
                   B      = max(0, ln Binom(r; d, 2·p̂_e) − ln Binom(r; d, p̂_e))   # summed over the cluster's days
                   F_burst= 1 + ln(1 + B)
5. Retrospective   M      = distinct outlets publishing ≥ 2 days after c ends that refer back to c's date/event
                   F_ret  = 1 + ln(1 + M)                            # do not penalise clusters too recent to have M
6. Salience        S      = ln(1 + V) × F_div × F_burst × F_ret
7. Gates           distinct outlets ≥ 2, or (1 outlet and M ≥ 1);  V ≥ 2;
                   drop bottom ~5% lexical entropy and recurring title templates
8. Selection       date = most-mentioned date if it holds ≥ 30% of the cluster's date mentions, else median pub date;
                   ≤ 1 moment per entity per day; suppress clusters within ±1 day with centroid cosine ≥ 0.8;
                   keep top 3 per ISO week + all above the entity's 90th-percentile S, capped ~12/month
```

The formula is multiplicative because of Petrović's gate-then-rank result. A one-outlet flood gets F_div = 0.5, and a routine day gets F_burst ≈ 1, so neither can win on volume alone. The log on V keeps a 500-article presidential day from counting 100 times as much as a 5-article event.

The same machinery handles both ends of the prominence range:

- **Prolific entities** are ranked mainly by burst against their own baseline and by retrospective mentions, and show their weekly peaks.
- **Rare entities** have shrunk baselines, so burst carries little signal for them. They show nearly everything that clears the absolute floors, which is the right outcome: for an entity with five articles a month, any multi-outlet event is a key moment.

The one-per-day rule governs **display, not clustering**. A president's two distinct same-day events must still land in separate clusters, or the purity gate fails. Salience then decides which one the page shows.

## Dense embeddings alone merge same-day events, so combine four signals

Every strong published news-event clusterer reaches its numbers by combining sparse lexical and entity similarity, a dense embedding and a time kernel. The ablations are blunt:

| Configuration (B-cubed F1) | Score | Source |
|---|---|---|
| Event-fine-tuned BERT, dense only | 68.98 | [Saravanakumar et al. 2021](https://ar5iv.arxiv.org/html/2101.11059) |
| TF-IDF only | 86.36 | same |
| TF-IDF + time | 91.72 | same |
| TF-IDF + dense + time | **94.76** (P 94.28 / R 95.25) | same |
| HDBSCAN, text-only BERT | 75.04 | [Jiang et al.](https://ar5iv.labs.arxiv.org/html/2112.06166) |
| HDBSCAN, time-fused BERT | 90.04 | same |

Miranda et al.'s timestamp features raised English precision from 92.9 to 98.2 using a Gaussian kernel with **σ = 72 hours**. A learned merge classifier beat a grid-searched threshold, 94.1 F1 against 82.8, which shows how sensitive a single threshold is ([Miranda et al. 2018](https://arxiv.org/html/1809.00540v1)). Time mostly helps with **recurring events**: including it cut the similarity between two daily stock-report clusters from 0.45 to 0.16 ([Jiang et al.](https://ar5iv.labs.arxiv.org/html/2112.06166)).

The closest structural match to "entity → events" is Tencent's Story Forest. It first groups documents into a coarse topic, then splits each topic into events with a **same-event pair classifier** (title cosine and first-sentence similarity among its features) followed by community detection. It reached homogeneity 0.960 and completeness 0.965 on 3,500 annotated documents and processed about 165k documents a day in about 26 seconds ([Liu et al. 2017](https://ar5iv.labs.arxiv.org/html/1803.00189)).

The LLM-era addition is LLM-TLS ([Hu et al. 2024](https://aclanthology.org/2024.acl-long.390.pdf)):

- It retrieves the top 20 embedding neighbours inside a 24-hour window (or under a same-date rule) and asks an LLM "same event?". A "yes" adds an edge.
- Retrieval mode reached **P 89.63 / R 79.74** on CrisisLTLSum in about 7 minutes. Global comparison reached P 87.27 / R 82.10 in about 35 minutes.
- Prompting GPT-4 to cluster directly averaged only 56.65 F1 with a standard deviation of 16.
- A follow-up adds an explicit check that event dates match, because similar descriptions on different dates are usually different events ([arXiv 2412.17408](https://arxiv.org/pdf/2412.17408)).

Two inferences follow for this corpus. First, the existing MiniLM vector covers only about 128 tokens of lead (ADR-008), and two different events for the same person share the same subject and ceremonial vocabulary. For that reason the newsletter's average-linkage cut of cosine distance 0.30 (`NEWSLETTER_CLUSTER_DISTANCE` in `newscrawler/core/constants.py`) should be expected to merge "Prabowo meets Xi" with "Prabowo opens a toll road" on the same day. Second, for a prolific entity, time cannot separate same-day events, so the separating evidence has to come from **co-entities and title words other than the entity itself**.

The proposed pipeline below follows from that. Every value in it is a starting point.

| Step | Proposed default | Evidence behind the mechanism |
|---|---|---|
| Input | Articles naming the entity in title or first two paragraphs | Lead position signals importance ([GDELT](http://data.gdeltproject.org/documentation/GDELT-Event_Codebook-V2.0.pdf)) |
| Syndication collapse | ±24 h and (SimHash Hamming ≤ 3 on title+lead, or MiniLM cos ≥ 0.95 with title Jaccard ≥ 0.6); keep earliest; carry outlet count to salience | k = 3 on 64-bit SimHash at web scale ([Manku et al. 2007](https://www.www2007.cpsc.ucalgary.ca/papers/paper215.pdf)) |
| Candidates | Δt ≤ 72 h (using `published_at` hours where present); top-30 MiniLM neighbours per article | 24 h window and top-20 retrieval ([LLM-TLS](https://aclanthology.org/2024.acl-long.390.pdf)) |
| Pair score | `0.35·cos_MiniLM + 0.30·cos_title_tfidf(aliases removed) + 0.25·idf_jaccard(co-entities − target) + 0.10·exp(−Δt²/2·24h²)` | Additive sparse + dense + Gaussian time ([Miranda](https://arxiv.org/html/1809.00540v1), [Saravanakumar](https://ar5iv.arxiv.org/html/2101.11059)) |
| Evidence floor | A pair must share ≥ 1 above-median-IDF co-entity or ≥ 1 non-entity title keyword, else cannot-link | Story Forest's "≥ 1 shared title word" rule ([Liu et al.](https://ar5iv.labs.arxiv.org/html/1803.00189)) |
| Clustering | Average linkage on `1 − score` over the sparse windowed graph, cut at score ≥ 0.55, cluster span ≤ 72 h; alternative: Leiden (CPM) on edges ≥ 0.55 | Leiden guarantees connected communities ([Traag et al. 2019](https://ar5iv.arxiv.org/html/1810.08473)) |
| LLM gate | For entities with > ~30 articles/day, merges scoring 0.45–0.65 go to an LLM with dated titles + leads; never merge across different stated dates | [LLM-TLS](https://aclanthology.org/2024.acl-long.390.pdf); date check ([arXiv 2412.17408](https://arxiv.org/pdf/2412.17408)) |
| Fallback (no budget) | Cut at 0.65, mandatory evidence floor, Δt ≤ 36 h for prolific entities; accept over-splitting | Owner priority: a split moment is cheaper than a mixed one |

The additive form is deliberate. `sim × exp(−Δt/τ)` lets a tiny time gap prop up a weak content match, which is exactly the same-day presidential failure. An additive time term can only add a bounded amount.

Several methods should not be the primary clusterer:

- **Single-pass incremental clustering** is order-dependent and its errors are permanent. A nightly batch over a closed window does not need to pay that price.
- **HDBSCAN** in its default `eom` mode tends to return one or two large clusters ([HDBSCAN docs](https://hdbscan.readthedocs.io/en/latest/parameter_selection.html)).
- **BERTopic's dynamic topics** fit one global model and only re-describe it per time bin, so membership never changes ([BERTopic docs](https://maartengr.github.io/BERTopic/getting_started/topicsovertime/topicsovertime.html)).
- **Connected components of LLM "yes" edges**, LLM-TLS's own rule, chain on a single wrong "yes". A new member should instead be judged against the cluster medoid.

Cost is not a concern. A 10% entity has about 900 articles in a 72-hour window, which is about 400k 384-dimensional dot products and well under a second. A full three-month distance matrix for that entity (about 27k articles, about 2.9 GB) must be avoided by clustering per window.

Once data exists, there is an upgrade path. Build **silver pairs** from structure already in the store: syndicated copies are must-links, and same-entity, same-day pairs with disjoint co-entities and different title keywords are cannot-links. Learn the four weights by logistic regression on them, which is a light analogue of Miranda's SVM-rank. Triplet fine-tuning of a small head raised F1 from 89.63 to 92.04 when an event-tuned dense model replaced a pretrained one inside TF-IDF + time ([Saravanakumar et al.](https://ar5iv.arxiv.org/html/2101.11059)). Switching to e5-large is worth an A/B test only as a second dense view. No evidence shows it separates Indonesian events better.

## Gate two precision properties and report everything recall-shaped

Every standard extrinsic clustering metric (purity, pairwise F, B-cubed, NMI, ARI, V-measure, CEAF) needs gold clusters. What transfers to this project is their decomposition. Amigó et al. showed that **B-cubed precision and recall are the only metrics satisfying all four formal constraints**: homogeneity, completeness, rag bag, and size versus quantity ([Amigó et al. 2009](https://link.springer.com/content/pdf/10.1007/s10791-009-9106-z.pdf)). The decomposition maps onto the owner's failure modes:

- **"Mixed-up moments" are the precision side**: homogeneity, B-cubed precision, pairwise precision.
- **Split moments are the recall side**: completeness, B-cubed recall, CEAF-e.
- **NMI, ARI, V-measure and TDT's detection cost fold both sides into one number.** They cannot say which failure happened, and they need gold anyway.

TDT's later cost weighting made misses costlier than false alarms ([UMass CIIR](https://ciir-publications.cs.umass.edu/pub/web/getpdf.php?id=261)), the opposite of this owner's preference. That is a further reason to gate the two rates separately rather than adopt a combined cost.

The benchmarks show where systems actually fail. On the standard news-stream data, every strong system sits near **94–95% B-cubed precision**, and pairwise precision reaches 97–99%. Yet all of them produce more clusters than gold: 276 to 873 against 222. CEAF-e scores sit in the 70s (76.93 for Saravanakumar, 69.57 for Miranda) while B-cubed F1 sits in the 90s, because B-cubed weights large clusters more and hides the fragmentation of small events ([Saravanakumar et al. 2021](https://ar5iv.arxiv.org/html/2101.11059); [Miranda et al. 2018](https://arxiv.org/pdf/1809.00540)). Two conclusions follow. A 0.90 lower bound on purity is demanding but consistent with the state of the art. Fragmentation, which shows up as duplicate moments, is the likelier failure and must be visible in the reported metrics.

LLM judges are credible for this job, with known biases:

- Zero-shot GPT-4 on pairwise cross-document event coreference **clearly beat crowdworkers and matched trained annotators**, but was overconfident and forced decisions on thin evidence ([Zhao et al. 2023](https://aclanthology.org/2023.conll-1.38/)).
- Strong judges agree with experts above 80%, about the level of agreement between humans. They show **position, verbosity and self-preference bias** ([Zheng et al. 2023](https://arxiv.org/abs/2306.05685)).
- Headline faithfulness frames well as NLI, with the article as premise and the headline as hypothesis ([ExHalder 2023](https://arxiv.org/pdf/2302.05852)).
- **Incorrect numbers** are a distinct, common class of headline hallucination ([multilingual headline hallucination, 2024](https://arxiv.org/html/2407.15975v1)).
- ROUGE stayed flat while truthfulness improved, so ROUGE is blind to faithfulness ([arXiv 2005.00882](https://arxiv.org/pdf/2005.00882v1)).

The Wilson score interval is the right bound at small n and near 1 ([Brown, Cai & DasGupta 2001](https://projecteuclid.org/journals/statistical-science/volume-16/issue-2/Interval-Estimation-for-a-Binomial-Proportion/10.1214/ss/1009213286.full)). The sample sizes below were computed with a one-sided z = 1.645 and verified for this report.

| Bar (one-sided 95% Wilson LB) | 0 fails | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|---|
| ≥ 0.90 | n ≥ 25 | 42 | 58 | 72 | 86 | 100 |
| ≥ 0.95 | n ≥ 52 | 87 | 118 | 147 | 175 | 202 |

Clearing LB ≥ 0.90 at n = 100 needs a true rate of about 95%. A system that is truly 92% pure needs about 600 samples to pass. A lower-bound gate is meant to behave this way.

### Pre-registered gates and report-only metrics

| Metric | Role | Proposed bar | Unit and protocol |
|---|---|---|---|
| **Moment purity** | Gate (`live:` judge run) | LB ≥ 0.90; n = 100, ≤ 5 fails (n = 58, ≤ 2 for a first look) | Uniform sample of **non-singleton** moments, stratified by entity-prominence tier. Both judges must say every member reports one event. For more than 8 members, judge each sampled member against the medoid. "Insufficient information" counts as FAIL. |
| **Label faithfulness** | Gate | LB ≥ 0.95; n = 118, ≤ 2 fails (or n = 87, ≤ 1) | Same draw as purity. A deterministic pre-check first: every number (compared by value, as SYS-87 already does) and every named entity in the label must occur in a member article. Then strict-AND judging of support (premise = members) and aboutness (the label names the cluster's event, not a side detail). |
| Date sanity | Cheap `live:` script gate | 100% | The moment's date lies within its members' publication span. |
| Duplicate-moment rate | Report (v2 gate candidate) | — | Judge "same event?" for each sampled moment against its nearest same-entity neighbour, with a Wilson interval. |
| Article-weighted pairwise precision | Report | — | One co-member pair per sampled article, comparable to the 94–98% literature range. |
| Adjacent-moment ratio | Report | Compare with 0.03 | Share of consecutive moments one day apart. ENTITIES ground truth is 0.03, systems 0.05–0.30 ([Ghalandari & Ifrim](https://arxiv.org/pdf/2005.10107v1.pdf)). |
| Size and singleton distribution, largest cluster per entity-day | Report | — | A sudden giant presidential cluster is a merge alarm. |
| Salient-coverage proxy | Report | — | Share of the entity's top multi-portal article groups that appear as moments. No gold-free estimator exists. |
| Judge calibration | Precondition | Flag ≥ 95% of spliced moments; false-fail ≤ 3% of pure anchors | Kappa plus per-class agreement on a deliberately mixed anchor set. |

The calibration precondition carries the most risk. Strict AND deflates the observed pass rate to roughly (1 − f)·p_true when the judges falsely fail pure moments at rate f. Above about 3%, the 0.90 bar becomes unreachable even for a good clusterer. This is arithmetic, not a cited result.

Kappa can also be low despite high raw agreement when the classes are skewed ([McHugh 2012](https://pmc.ncbi.nlm.nih.gov/articles/PMC3900052/)). The anchor set therefore needs **synthetic splices** of two different events' articles, which double as a mutation test that the judge can see mixing at all.

Neither judge should be the model that writes the labels, following Dial-In LLM's separate-evaluator rule ([arXiv 2412.09049](https://arxiv.org/pdf/2412.09049)). Item order should be randomised.

**ROUGE in any form**, and Date-F1 against a reference, should be neither gated nor reported. There is no reference timeline, the labels are 5–10 words long, and Ghalandari & Ifrim showed these metrics **reward redundant adjacent dates**: forcing a system to skip them lowered every score ([Ghalandari & Ifrim 2020](https://arxiv.org/pdf/2005.10107v1.pdf)).

## No Indonesian benchmark exists, and English reference numbers sit low

| Resource | What it is | Reference numbers | Use here |
|---|---|---|---|
| **ENTITIES** ([Ghalandari & Ifrim 2020](https://arxiv.org/pdf/2005.10107)) | 47 CNN Fast Facts entity timelines over Guardian articles. About 959 articles, about 600 publication dates and about 23 ground-truth dates each; spans about 12 years | Date-F1: CLUST 0.174, DATEWISE 0.205, LLM-TLS 0.242, hybrid **0.254**, date oracle 0.757. AR-1: 0.051 / 0.057 / 0.091 / 0.099, full oracle 0.232 ([Hu et al. 2024](https://aclanthology.org/2024.acl-long.390.pdf)) | Regression check that the ranking code behaves like CLUST or LLM-TLS before porting. The closest analogue: about 6% of dates kept. |
| T17 / CRISIS | Topic timelines, 19 and 22 | Best Date-F1 about 0.558 / 0.337 | Secondary sanity check only |
| Miranda 2018 news streams ([arXiv 1809.00540](https://arxiv.org/html/1809.00540)) | English/German/Spanish, 222/118/149 test clusters, about 39 docs per cluster | Pairwise F1 94.1 / 97.1 / 94.2; B-cubed F1 up to 94.76 (Saravanakumar) | An upper bound. Clusters are large multi-day stories, far easier than same-entity moments. |
| CrisisLTLSum ([Hu et al. 2024](https://aclanthology.org/2024.acl-long.390.pdf)) | Crisis tweet event timelines, 162 test timelines | LLM-TLS clustering P 89.63 / R 79.74 | Precedent for an LLM same-event judge |
| SemEval-2022 Task 8 ([Chen et al. 2022](https://aclanthology.org/2022.semeval-1.155.pdf)) | About 10k multilingual article pairs rated for same news story; **no Indonesian** | Best Pearson 0.818; human α 0.77 | Encoder sanity check (AUC on OVERALL), restricted to high-ENT pairs to mimic "same entity, different event" |
| Open-TLS, TIM, DTELS (Chinese) | 2025 open-domain or dynamic-granularity TLS sets ([CHRONOS](https://arxiv.org/html/2501.00888v1); [TIM](https://arxiv.org/abs/2506.21616); [DTELS](https://arxiv.org/html/2411.09297v1)) | CHRONOS on Open-TLS Date-F1 0.343 | Background only |
| Indonesian | 926-sentence event geoparsing set ([IEEE DataPort](https://ieee-dataport.org/open-access/event-geoparsing-indonesian-news-dataset)); 3,000 news items with auto-generated clusters ([JOIV 2021](https://doaj.org/article/78e1ca76a92c4c5c8bb985363511e403)); 150k unlabelled articles ([Mendeley](https://data.mendeley.com/datasets/2zpbjs22k3/1)) | None usable as gold | None for clustering evaluation |

Three facts from these benchmarks shape expectations. First, **ENTITIES is the hardest dataset**, and "highly popular topics are harder to summarize". The number of dates correlates with AR1-F at −0.41 to −0.50, so the president's timeline, not a rare company's, is where quality will sag ([Ghalandari & Ifrim 2020](https://arxiv.org/pdf/2005.10107)). Second, **only 51% of ENTITIES' editor-chosen dates had an article published that day**, so recall against any external "true" timeline is capped by crawl coverage. Third, Hu et al.'s ablation found that a short **LLM-written, entity-focused event summary per article** lifted ENTITIES Date-F1 from about 0.14 (headline or lead) to 0.242 ([Hu et al. 2024](https://aclanthology.org/2024.acl-long.390.pdf)). That supports using LLM summaries as a clustering input, not only as display labels.

If these Indonesian timelines were ever scored against Wikipedia, Date-F1 near 0.2–0.3 would be state of the art, not a failure. Because no Indonesian gold set exists, method selection must rest on the in-house silver pairs and the judge panel.

## Eight traps that inflate volume or hide mixed moments

| Trap | What goes wrong | Counter | Basis |
|---|---|---|---|
| Scheduled news (BI rate, BPS releases, daily IHSG/rupiah wraps) | High volume and many outlets every cycle | Entity-relative burst; retrospective mentions; time term separates recurring templates (0.45 → 0.16) | [Jiang et al.](https://ar5iv.labs.arxiv.org/html/2112.06166); inference |
| Market-wrap and list articles | Mention many entities without being about them | Centrality filter; entropy and template gate (H < 3.5 lifted AP 24.5 → 34.0) | [Petrović et al.](https://aclanthology.org/N10-1021.pdf) |
| One outlet flooding, plus syndication within media groups and of wire copy | Raw counts reward rewrites | Canonical collapse (earliest wins); per-outlet cap; D_eff; optionally treat a media group as one source | [US7568148B1](https://patents.google.com/patent/US7568148); inference |
| Weekday dips and crawl gaps | False bursts or missing ones | Divide by total daily volume d_t | [GDELT](http://data.gdeltproject.org/documentation/GDELT-Event_Codebook-V2.0.pdf); [Kleinberg](https://www.cs.cornell.edu/home/kleinber/bhs.pdf) |
| Rare-entity z-score blowups; Poisson tails for presidents | Every article is "bursty"; every busy day "surprising" | Shrunk baseline (α pseudo-count); negative-binomial tail; floors before burst | Inference from standard empirical Bayes |
| Preview and agenda pieces, retrospectives | Moment attached to the wrong day | Date by the most-mentioned date only when frequent enough, else median publication date (not earliest) | [Leban et al.](https://archives.iw3c2.org/www2014/proceedings/companion/p107.pdf); [Ghalandari & Ifrim](https://arxiv.org/abs/2005.10107) |
| Date-mention counts that count publication datelines | If datelines such as "Jakarta, Senin (23/11)" are counted, MENTIONCOUNT collapses into PUBCOUNT (which scored 0.135 vs 0.159 Date-F1 on ENTITIES) | Exclude the dateline and same-day self-references; count only later articles' references. Verify the house styles on the store. | Inference; numbers from [Ghalandari & Ifrim](https://arxiv.org/pdf/2005.10107) |
| Metrics that look good while readers suffer | Singletons inflate purity; B-cubed hides small-event fragmentation; kappa collapses on skewed anchors; LLM-edge connected components chain | Exclude singletons; sample per moment; spliced anchors; medoid-based membership | [Saravanakumar](https://ar5iv.arxiv.org/html/2101.11059); [McHugh](https://pmc.ncbi.nlm.nih.gov/articles/PMC3900052/) |

Two further cautions apply. The retrospective term structurally **under-scores the newest clusters**: a moment from yesterday cannot yet have later references. Recent clusters should be scored without that factor rather than penalised. And Google's patents describe claims from 2002–2018. No public description of current Google News "Full Coverage" ranking was found.

## What sources establish versus what dev draws must settle

The sources establish mechanisms and directions:

- Count canonical reports and distinct contributors rather than articles.
- Gate on entropy before ranking.
- Normalise by corpus volume.
- Measure burst relative to the entity's own share (s = 2, γ = 1 are Kleinberg's documented defaults).
- Date-reference counts beat size, and supervised rankers did not help.
- Allow one event per day.
- Combine sparse, dense and time signals; dense-only is weakest.
- SimHash k = 3 is a validated near-duplicate cut at web scale.
- Use B-cubed-style decomposition, Wilson bounds and NLI-framed faithfulness.

Everything numeric below is a proposal. Under ADR-035, each must be measured on development draws in an `EXPERIMENTS.md` entry before a build ticket freezes it.

| Proposed default | Experiment that should set it |
|---|---|
| Pair-score weights 0.35/0.30/0.25/0.10, cut 0.55, LLM band 0.45–0.65, fallback 0.65 | Sweep on silver pairs; pick the loosest cut whose judged impurity upper bound stays under the bar, then check over-splitting on nearest same-day pairs |
| σ = 24 h, 72 h window and span, 36 h fallback | Same sweep, split by entity tier |
| Syndication: SimHash ≤ 3 or cos ≥ 0.95 with title Jaccard ≥ 0.6 (the notes also floated MinHash ≥ 0.8 or cos ≥ 0.9) | Judge a sample of each candidate rule's merged groups for identical events; also measure the Indonesian syndication rate, which no source reports |
| Per-outlet cap 3; F_div saturation; α = 2,000; 28-day baseline; 90th percentile; top 3 per week; 12 per month | Ablation of each salience factor (V only, +div, +burst, +ret) with the judge panel comparing paired timelines; no source weights these on entity timelines |
| Entropy bottom 5%; 30% date-mention share; ±1 day / 0.8 suppression | Spot-sample suppressed and dropped clusters with the judge |
| Purity LB ≥ 0.90 (n = 100, ≤ 5); faithfulness LB ≥ 0.95 (n = 118, ≤ 2) | Run the panel on dev draws first to confirm the system lands near 95% and 98–99%, and that judge false-fail ≤ 3%. Otherwise the bar is unreachable or the gate is blind. |

## Conclusion

The literature changes the shape of the problem more than it supplies constants. Salience turns out to be the easy half: simple, gated counts of independent coverage have matched or beaten every learned ranker tried. The hard half is the clustering's precision for prolific entities. The president's page is where general-purpose embeddings, time proximity and connected-component chaining all push toward the owner's worst failure, and none of the public benchmarks measures that intra-entity, same-day case. The highest-value early experiment is therefore not a salience ablation. It is a purity sweep on the top 20 entities, with spliced anchors proving the judges can see mixing before any number is trusted.

One cheap design choice pays off twice. Building the syndication collapse first yields free must-link pairs for tuning the clusterer, and the same collapse gives the canonical-report counts that salience runs on. The structure the pipeline needs to evaluate itself without hand labels is largely already in the archive.

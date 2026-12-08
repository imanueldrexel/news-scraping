# Salience scoring of news event clusters (volume, source diversity, velocity/burst)

Setting assumed throughout: about 30 Indonesian portals, about 90k articles a month (about 3,000 a day), a 3-month archive. For each person or organisation, the articles where that entity is central are clustered into events ("key moments") and placed on a timeline. Prolific entities, such as a president in about 10% of articles (about 300 a day), and rare entities (a few articles a month) must both get sensible timelines.

## 1. How production and research systems score event/story salience

### Takeaway
No system found uses an exotic score. Every one ranks clusters by some count of coverage (articles, distinct sources or users, canonical non-duplicate documents). Most then add one correction:
- recency (Google News patent);
- diversity or sub-cluster count (Google, Petrović);
- a junk filter (Petrović's entropy);
- normalisation by total volume (GDELT);
- "how often is this date referred to" (TLS literature).

In the timeline-summarisation literature, the best *unsupervised* cluster ranker is how often the corpus refers back to the cluster's date. It beats raw cluster size, and supervised regressors did not beat it.

### Cited Findings

**Google News patents, "clustering news content based on freshness and quality of source" (US 7,568,148; priority 2002-09-20; family US 8,225,190 / 9,361,369 / 10,095,752)**
- Each cluster is scored on five parameters and the scores are **added**, then "the clusters are sorted by score":
  1. recency;
  2. source quality;
  3. number of canonical (non-duplicate) documents;
  4. number of sub-clusters, used as the diversity measure;
  5. match to predetermined important topics (e.g. world or national news).

  — [US7568148B1, Google Patents](https://patents.google.com/patent/US7568148)
- Recency is a **step function over age bins**, not a continuous decay: <60 min ×24, 60 min–2 h ×20, 2–4 h ×15, 4–24 h ×3, >24 h ×−1. The cluster recency score is Σ(documents in bin × bin weight). The patent's own worked example (Eq. 1) is internally inconsistent: the text says 2 docs but the equation uses 3. — [US7568148B1](https://patents.google.com/patent/US7568148)
- Diversity: "The number of sub-clusters within a cluster may be utilized to measure the amount of diversity of documents." A distinct-source count is *not* stated as an explicit cluster factor in this patent; sub-cluster count stands in for it. — [US7568148B1](https://patents.google.com/patent/US7568148)
- Other passages in the same family say many contributing sources indicate "a popular and/or an important topic", and that diversity of contributing sources, including international spread, can raise a cluster's score. — [US 10,095,752 (Justia)](https://patents.justia.com/patent/10095752); [US10095752 (Google Patents)](https://patents.google.com/patent/US10095752)
- Syndication and duplicates:
  - Same-source duplicates are removed after text comparison.
  - For cross-source identical text, "the first source to publish identical documents may be considered the original author, and the corresponding document is considered the canonical version".
  - Within sub-clusters "the canonical document is identified by the earliest publication time."

  — [US7568148B1](https://patents.google.com/patent/US7568148)
- Source quality comes from notoriety (views/hits, circulation, inbound links) and tier. Topical importance of a source "may be proportional to the percentage of documents from the source which match the subject matter of the topic". A top "golden" tier is targeted at "between 5% to 10% of all sources". — [US7568148B1](https://patents.google.com/patent/US7568148)
- A cluster similar to clusters the user has already viewed "may be rated lower than dissimilar sorted clusters", a novelty penalty. — [US7568148B1](https://patents.google.com/patent/US7568148)
- Caveat: these are patent claims from 2002–2018. They show what Google claimed, not current Google News behaviour. One family member is listed as expired. — [Justia listing](https://patents.justia.com/patent/10095752)
- A 2013 third-party analysis of a related Google application reports metrics such as the "number of original named entities the source news produces within a cluster" and counts of original sentences, noting some metrics favour large publishers. — [Contently, 2013](https://contently.com/2013/06/12/what-publishers-can-learn-from-googles-patented-news-article-rankings/) (secondary source)

**GDELT 2.0 Event Codebook (Leetaru, Feb 2015)**
- `NumMentions` (total mentions across all documents, counting multiple mentions per document), `NumSources` (distinct information sources) and `NumArticles` (distinct documents) are each described as usable "as a method of assessing the 'importance' of an event: the more discussion of that event, the more likely it is to be significant." — [GDELT Event Codebook V2.0](http://data.gdeltproject.org/documentation/GDELT-Event_Codebook-V2.0.pdf)
- GDELT explicitly recommends **normalising by the universe**: "The total universe of source documents … varies over time, so it is recommended that this field be normalized by the average or other measure of the universe of events during the time period of interest." This appears for all three count fields. — [GDELT Event Codebook V2.0](http://data.gdeltproject.org/documentation/GDELT-Event_Codebook-V2.0.pdf)
- `IsRootEvent`: "events occurring in the lead paragraph of a document tend to be the most 'important'" (a finding attributed to ICEWS). The Mentions table's `SentenceID` is offered for "measures of the 'importance' of an event's positioning within an article." — [GDELT Event Codebook V2.0](http://data.gdeltproject.org/documentation/GDELT-Event_Codebook-V2.0.pdf)
- `AvgTone` (−100..+100, typically −10..+10) is described as "a subtle measure of the importance of an event". Example: a riot with an extremely negative tone suggests a more serious occurrence than one with a slightly negative tone. `GoldsteinScale` (−10..+10) is per event *type*, not per instance. — [GDELT Event Codebook V2.0](http://data.gdeltproject.org/documentation/GDELT-Event_Codebook-V2.0.pdf)
- Caveat: these counts refer only to the 15-minute update in which the event was first seen. For coverage over time, GDELT points users to the Mentions table. — [GDELT Event Codebook V2.0](http://data.gdeltproject.org/documentation/GDELT-Event_Codebook-V2.0.pdf)

**Event Registry (Leban, Fortuna, Brank, Grobelnik; WWW 2014 companion; ISWC 2014 demo)**
- About 75,000 sources and 100k–200k articles a day at the time.
- One online clustering instance runs per language. Articles are represented by title + body + named entities, with "entities … assigned much higher weights than ordinary words".
- Clusters are re-evaluated every n added articles. Splits use BIC; merges use cosine plus Lughofer's ellipsoid criterion. Clusters are dropped from clustering once their articles are more than k days old.

  — [Leban et al., WWW 2014 companion](https://archives.iw3c2.org/www2014/proceedings/companion/p107.pdf)
- Cross-lingual clusters are merged by an SVM. Its features include cross-lingual similarity, the overlap of most-frequent entities, time difference, time variability and cluster quality. The event date is the most frequently referenced date if it is "frequent enough", otherwise the cluster's average article date. The average is used rather than the earliest date to resist misassigned old articles. — [Leban et al., WWW 2014](https://archives.iw3c2.org/www2014/proceedings/companion/p107.pdf)
- The user-facing salience knob is a **minimum event coverage** filter. In the current API it is `minArticlesInEvent` ("reported in at least minArticlesInEvent articles, regardless of language"). Events can be sorted by `size` (number of articles) or `socialScore` (shares). — [Leban et al. 2014](https://archives.iw3c2.org/www2014/proceedings/companion/p107.pdf); [Event Registry Events API profile (apis.io)](https://apis.io/apis/event-registry/event-registry-events-api/); [example payload: eventsSortBy=size, minArticlesInEvent=10](https://apis.io/examples/event-registry/search-events/) (third-party mirrors of the API docs)
- Articles carry a duplicate flag. `isDuplicateFilter` = `skipDuplicates` / `keepOnlyDuplicates` / `keepAll` (default). — [Event Registry node-js wiki](https://github.com/EventRegistry/event-registry-node-js/wiki/Searching-for-articles); [Event Registry help: misc filters](https://help.eventregistry.org/search-filter-for-articles-miscellaneous)
- An ISWC 2014 demo paper by the same authors states the pipeline more compactly. A cluster that reaches a size threshold becomes an event. — [Leban et al., ISWC 2014 P&D, CEUR Vol-1272](https://www.ceur-ws.org/Vol-1272/paper_19.pdf) (seen via search summary only; threshold value not confirmed)

**Petrović, Osborne & Lavrenko, "Streaming First Story Detection with application to Twitter" (NAACL 2010)**
- Novelty is the distance to the nearest neighbour (cosine), found with LSH. Because LSH alone did poorly, each tweet is also compared against a fixed number of most-recent documents. Threads are formed by linking a tweet to its nearest neighbour when the distance is below threshold t. They "set t = 0.5" and found t ∈ [0.5, 0.6] gives "very much the same" results. — [Petrović et al. 2010](https://aclanthology.org/N10-1021.pdf)
- Thread ranking for "important events" (average precision, events vs rest):

  | Ranking | Events vs rest (AP) |
  |---|---|
  | random | 16.5 |
  | thread size | 24.1 |
  | **unique users** | 24.5 |
  | **entropy filter + unique users** | **34.0** |

  The entropy filter moves threads with H < 3.5 to the back of the list. Size and users alone were *not* significantly better than random by a sign test; entropy+users was (p ≤ 0.01). — [Petrović et al. 2010](https://aclanthology.org/N10-1021.pdf)
- Thread entropy is H = −Σ_i (n_i/N) log(n_i/N) over word counts in the thread. AP as a function of the entropy threshold: 2 → 24.8, 2.5 → 27.6, 3 → 30.0, 3.5 → 34.0, 4 → 33.2, 4.5 → 29.4. "Most spam threads have very low entropy". — [Petrović et al. 2010](https://aclanthology.org/N10-1021.pdf)

**Timeline summarisation (TLS) date and cluster selection**
- Ghalandari & Ifrim, "Examining the State-of-the-Art in News Timeline Summarization" (ACL 2020).
  - Date selection methods from Tran et al. (2013):
    - PUBCOUNT, the number of articles published on a date;
    - MENTIONCOUNT, the number of sentences that mention the date;
    - SUPERVISED, classification or regression on features that "mostly include the publication count and different variants of counting date mentions".
  - "SUPERVISED works best, closely followed by MENTIONCOUNT."

  — [Ghalandari & Ifrim 2020, arXiv 2005.10107](https://arxiv.org/abs/2005.10107)
- They note two failure modes of count signals: the counts "usually do not perfectly correlate with ground-truth dates", and "high values often cluster around important dates, i.e., a 'correct' date is often surrounded by other, 'incorrect' dates with similarly strong signals." — [Ghalandari & Ifrim 2020](https://arxiv.org/abs/2005.10107)
- Their clustering TLS (CLUST) works as follows:
  - TF-IDF article vectors;
  - Markov Clustering on a graph whose edges join articles published ≤1 day apart, weighted by cosine;
  - cluster date = the date most frequently mentioned inside the cluster (HeidelTime).

  Cluster ranking options tested:
  - SIZE (article count);
  - DATEMENTIONCOUNT ("how often the cluster date is mentioned throughout the input collection");
  - REGRESSION on article count, first-to-last span in days, max publication-date count, max date-mention count and sum of date-mention counts.

  "Ranking by DATEMENTIONCOUNT works better than the supervised methods, showing that predicting the suitability of clusters for timelines is difficult." — [Ghalandari & Ifrim 2020](https://arxiv.org/abs/2005.10107)
- CLUST then takes the top-l clusters and **skips a cluster whose date is already "used"**, giving one event per day. "In initial experiments, this leads to better results than alternatives, e.g., allowing multiple summaries of length k per day." — [Ghalandari & Ifrim 2020](https://arxiv.org/abs/2005.10107)
- CLUST underperforms the date-wise method on T17 and Crisis, but **beats Martschat 2018 on the ENTITIES dataset** (47 entity-centric topics, the closest benchmark to an entity timeline). On the other datasets it "often merges articles from close dates together that would belong to separate events". Highly popular topics (many articles and dates) are harder. — [Ghalandari & Ifrim 2020](https://arxiv.org/abs/2005.10107)
- Automatic timelines contain many adjacent dates (1 day apart) that describe the same event. Ground-truth timelines do not. — [Ghalandari & Ifrim 2020](https://arxiv.org/abs/2005.10107)
- Martschat & Markert, "A Temporally Sensitive Submodularity Framework for Timeline Summarization" (CoNLL 2018).
  - Their date-importance term f_DateRef ("for each date how many sentences refer to it") is "one well-performing date selection baseline". It is added unweighted to the submodular objective.
  - Date-selection F1 (TLSConstraints → TLSConstraints + f_DateRef): timeline17 0.482 → 0.517, crisis 0.180 → 0.248.
  - Oracle date F1 is 0.87 and 0.95. Date selection is the largest gap to the oracle.

  — [Martschat & Markert 2018, arXiv 1810.07949](https://ar5iv.arxiv.org/html/1810.07949); [ACL Anthology K18-1023](https://aclanthology.org/K18-1023/)

**Reuters Tracer (Liu et al., IEEE Big Data 2017)**
- Twitter, about 12M tweets a day. Clusters of conversation are the proxy for events: an event is assumed when several people discuss something at once. Newsworthiness is a learned *ranking* on a 3-grade scale (newsworthy / partially (local) / not), with NDCG 0.84. — [Liu et al. 2017, arXiv 1711.04068](https://arxiv.org/abs/1711.04068)
- Latency example: in the October 2017 Las Vegas shooting, a cluster was triggered at 1:22 a.m. but met feed criteria at 1:39 a.m. This shows a coverage threshold trades latency for precision. — [Liu et al. 2017](https://ar5iv.arxiv.org/html/1711.04068)

**Twitter event detection (survey descriptions)**
- TwitterMonitor (Mathioudakis & Koudas 2010) flags bursty keywords with a one-pass "QueueBurst" routine, then groups them into trends by co-occurrence ("GroupBurst"). — [Event Detection and Retrieval on Social Media (survey, arXiv 1807.03675)](https://arxiv.org/pdf/1807.03675); [Processing Social Media Messages in Mass Emergency (arXiv 1407.7071)](https://arxiv.org/pdf/1407.7071)
- EDCoW (Weng & Lee 2011) builds per-word signals, detects bursts with a wavelet transform over a sliding window, and scores events by the number of words and the strength of their cross-correlation. — [survey, arXiv 1807.03675](https://arxiv.org/pdf/1807.03675)

### Inferences
- Across Google, Event Registry, Petrović and GDELT, the *unit* that counts is closer to "independent reports" than to raw articles: canonical documents, unique users, distinct sources, non-duplicate articles. Raw article count is the weakest of the volume signals; Petrović's thread size vs unique users is the one measured comparison.
- The TLS result (date-mention count > cluster size) is the most directly transferable evidence for a 3-month archive. A key moment is one that **later articles keep referring back to**. That retrospective signal is available offline, is much harder for one outlet to inflate, and handles the "scheduled news" bias, since a routine weekly release is rarely referred back to.
- "One moment per day" (CLUST's skip rule) and the adjacent-date redundancy finding both argue for a temporal non-maximum suppression step after scoring.

### Gaps
- No public description of Google News "Full Coverage" or "Top stories" ranking newer than the patents was found. Current behaviour is unknown.
- Yahoo, Bloomberg or Reuters *news* story-ranking papers beyond Reuters Tracer (Twitter-based) were not reached in this pass.
- The Event Registry event-creation size threshold value and the Tran et al. (2013/2015) feature list were not verified from the primary PDFs.

## 2. Burst/velocity detection: methods, computation, defaults

### Takeaway
Use Kleinberg's **batched binomial** automaton, or its cheap equivalent: a binomial/Poisson surprise of the entity's daily count *against the total day's volume*. It is principled, has documented defaults (s = 2, γ = 1), and its "burst weight" is a ready-made salience number. A rolling-mean difference or z-score (Buntain et al.: k = 10 previous windows) is the simplest baseline. Bayesian online change-point detection is heavier and only needed for streaming regime shifts.

### Cited Findings

**Kleinberg 2002, "Bursty and Hierarchical Structure in Streams" (KDD 2002; journal version DMKD 2003)**
- **Infinite-state automaton A*_{s,γ}.** The base state q0 has exponential rate α0 = n/T (uniform arrivals). State q_i has rate α_i = (n/T)·s^i with s > 1. Moving up from q_i to q_j costs (j−i)·γ·ln n; moving down is free. The state sequence that minimises the total cost is found by Viterbi-style dynamic programming. "γ will often be set to a default value of 1." s "controls the 'resolution'", and γ "controls the ease with which the automaton can change states." — [Kleinberg 2002](https://www.cs.cornell.edu/home/kleinber/bhs.pdf)
- **Batched (enumerating) version B_{s,γ}, the one relevant to daily news counts.** Batch t has d_t total documents, of which r_t are relevant. The expected relevant fraction is p0 = R/D overall and p_i = p0·s^i, with states only where p_i ≤ 1. The state cost is σ(i, r_t, d_t) = −ln[ C(d_t, r_t) · p_i^{r_t} · (1−p_i)^{d_t−r_t} ], the binomial negative log-likelihood. Transitions cost the same as in A*. The experiments use the two-state B²_s with s = 2 ("B²₂"). — [Kleinberg 2002](https://www.cs.cornell.edu/home/kleinber/bhs.pdf)
- **Burst weight.** For a burst [t1, t2] the weight is Σ_{t=t1}^{t2} (σ(0, r_t, d_t) − σ(1, r_t, d_t)): "the improvement in cost incurred by using state q1 over the interval rather than state q0 … bursts of larger weight correspond to more prominent periods of elevated activity." Weights in an optimal sequence are non-negative, and bursts are ranked by weight. — [Kleinberg 2002](https://www.cs.cornell.edu/home/kleinber/bhs.pdf)

**Rolling-average difference (Buntain, Lin & Golbeck, "Learning to Discover Key Moments in Social Media Streams", arXiv 2015 / ICWSM 2016)**
- RawBurst: Δ_{t,k} = freq(t) − avg(k, t), "the difference between the number of messages seen in the current time slice and the average number of messages seen over the past k time slices". Alarm when Δ ≥ ρ.
- Defaults: slice δ = 60 s, window ω = 180 s, **k = 10 previous windows**, delay tolerance τ = 2, retweets discarded.
- The learned LABurst model's most important per-token features were frequency regression (slope of the log-frequency fit; −2.05 AUC when ablated) and **entropy** of messages containing the token (−1.90). Removing the average-difference features slightly *improved* AUC (+0.72).
- Composite AUCs: LABurst 0.70, RawBurst 0.65, TokenBurst 0.72.

  — [Buntain et al., arXiv 1508.00488](https://ar5iv.labs.arxiv.org/html/1508.00488) (venue not stated on the arXiv page; ICWSM 2016 is the published version to my knowledge, not verified here)

**Probabilistic feature bursts (Fung, Yu, Yu & Lu, "Parameter Free Bursty Events Detection in Text Streams", VLDB 2005)**
- Feature-pivot method. It detects bursty features from the probability of the number of documents containing a feature in a time window (a binomial-style model), then greedily groups bursty features into events with a cost function. It was evaluated on a Hong Kong English newspaper. — [Fung et al. VLDB 2005](https://www.vldb.org/conf/2005/papers/p181-fung.pdf); [survey description](https://arxiv.org/pdf/1807.03675) (exact distribution not verified from the PDF)

**Bayesian Online Change-point Detection (Adams & MacKay, arXiv 0710.3742, 2007)**
- Maintains a posterior over the *run length*, the time since the last change point, by message passing. At each step the run length either grows by one or resets to zero. — [Adams & MacKay 2007](https://arxiv.org/abs/0710.3742)
- The usual configuration is a constant hazard H = 1/λ (expected segment length λ) with a conjugate observation model. For counts, Poisson–Gamma gives a negative-binomial predictive distribution. — [Adams & MacKay 2007, ar5iv](https://ar5iv.arxiv.org/html/0710.3742) (hazard form from my reading of the paper; not re-quoted here)

**Collective-attention peaks (Lehmann, Gonçalves, Ramasco & Cattuto, WWW 2012)**
- Hashtag popularity peaks fall into **discrete dynamical classes** (activity concentrated before, at, or after the peak), linked to the kind of real-world event behind them. Popularity is "mostly driven by exogenous factors." — [Lehmann et al. 2012, arXiv 1111.1896](https://arxiv.org/abs/1111.1896v1)

### Inferences
- **Recommended burst statistic.** Use Kleinberg's binomial σ with d_t = total corpus articles on day t, not just the entity's articles. Computing p0 per entity from that entity's own 3-month history makes the burst *relative to the entity*. Normalising by d_t also cancels weekday dips and crawler outages, which GDELT's "normalise by the universe" advice also asks for. Defaults to start from: two states, s = 2, γ = 1, daily batches.
- **Cheap equivalent without the automaton.** Compute a one-sided binomial or Poisson surprise for each cluster's peak day: surprise = −log10 P(X ≥ r_t | Binomial(d_t, p̂_e)), where p̂_e is the entity's baseline share over a trailing window that excludes the cluster's own days (e.g. 28 days). For over-dispersed entities (politicians with news-cycle swings) use a negative-binomial (Poisson–Gamma) tail instead. A Poisson tail would flag every busy day of a president as surprising.
- **z-scores** over a rolling baseline, z = (r_t − mean_k)/sd_k with k ≈ 7–28 days, are fine for prolific entities. They are unstable for rare entities: sd ≈ 0, a single article gives z → ∞. Add a variance floor (sd ≥ sqrt(mean + 1)) or use the binomial/NB surprise instead.
- BOCPD is overkill for an offline 3-month archive where all data is known. Kleinberg's offline Viterbi solves the same segmentation problem exactly.

### Gaps
- No primary source found giving an industry-standard z-score threshold (e.g. z ≥ 3) or rolling-window length for *news* trending. Twitter's trending algorithm is not publicly documented in a primary source located here.
- No study found comparing Kleinberg vs z-score vs NB surprise on news event salience head-to-head.

## 3. Source diversity: distinct outlets vs entropy vs syndication-adjusted counts

### Takeaway
Count **independent reports, not articles**:
1. collapse near-duplicates and syndicated copies to one canonical document (earliest publication wins, per Google);
2. count distinct outlets;
3. to resist one outlet publishing 15 rewrites, use either a per-outlet cap or the effective number of outlets, exp(Shannon entropy) of the outlet distribution.

Unique-contributor counts beat raw size in Petrović's measured comparison, and an entropy-based filter beat both.

### Cited Findings
- Google patent: same-source duplicates are removed. Cross-source identical copies are collapsed to the earliest as canonical, and only canonical docs count ("scored higher when there are more canonical documents within the cluster"). Diversity is measured by the number of sub-clusters, i.e. distinct angles inside the story. — [US7568148B1](https://patents.google.com/patent/US7568148)
- GDELT distinguishes NumMentions (inflated by multiple mentions per doc), NumArticles and NumSources, and recommends normalising each. — [GDELT Event Codebook V2.0](http://data.gdeltproject.org/documentation/GDELT-Event_Codebook-V2.0.pdf)
- In GDELT's GKG, articles with identical extracted location, theme, person and organisation sets are collapsed into one row, with `NumArticles` = the number of collapsed copies: a built-in syndication collapse. — [GDELT tutorial (Chengjun Wang)](https://chengjun.github.io/mybook/03-gdelt.html) (secondary description of the GKG codebook)
- Event Registry exposes article-level duplicate detection (`isDuplicateFilter=skipDuplicates`). — [Event Registry wiki](https://github.com/EventRegistry/event-registry-node-js/wiki/Searching-for-articles)
- Petrović 2010: unique users (24.5 AP) ≥ thread size (24.1) > random (16.5). Moving low-entropy threads (H < 3.5) to the back raises AP to 34.0, because spam and repetitive threads have low lexical entropy. — [Petrović et al. 2010](https://aclanthology.org/N10-1021.pdf)
- Buntain et al. 2015: entropy of messages containing a token is the second most important burst feature (−1.90 AUC on ablation). — [Buntain et al.](https://ar5iv.labs.arxiv.org/html/1508.00488)

### Inferences
- **Effective outlets** D_eff = exp(H_src), with H_src = −Σ_o p_o ln p_o and p_o = (canonical articles from outlet o in the cluster) / (canonical articles in the cluster). This is the Hill number of order 1. It equals the distinct-outlet count when coverage is even and drops toward 1 when one outlet dominates. Example: 10 articles from outlet A plus 1 each from B and C gives distinct = 3, D_eff ≈ 1.9. The simplest alternative is a per-outlet cap: count min(n_o, 2) per outlet.
- **Near-duplicate collapse for this corpus.** Indonesian portals syndicate heavily, both within a group (e.g. the Kompas Gramedia or Emtek portals) and from Antara wire copy. Use title+lead near-duplicate detection (MinHash/shingles, or a high cosine on the existing MiniLM L1 embedding) and keep the earliest copy as canonical. It is worth also treating outlets in the same media group as one "source family" for diversity. That is a design inference; no source found measures Indonesian syndication.
- Lexical entropy of the cluster (Petrović) is a cheap junk detector for templated clusters, e.g. repeated stock-quote or market-wrap boilerplate.

### Gaps
- No primary source found that quantitatively compares distinct-count vs entropy vs capped counts for *news* cluster ranking. The comparison above rests on Petrović's tweet threads plus general diversity measures.
- Media-group ownership data for the ~30 Indonesian portals is not covered here.

## 4. Normalisation and combination of components

### Takeaway
The only fully specified production formula found (Google's patent) is an **additive** sum of heterogeneous scores. The research systems that ranked well used **one count plus a gate or filter** (Petrović: entropy gate, then unique users; CLUST: date-mention count, then one-per-day suppression). Supervised combinations of count features did *not* beat the single best count in TLS. Prefer a simple, log-scaled, multiplicative or gated combination over tuned weights.

### Cited Findings
- Google: five component scores are summed and clusters sorted by the total. The factors "may be weighted according the desired importance". No weights are published beyond the recency bins. — [US7568148B1](https://patents.google.com/patent/US7568148)
- GDELT: normalise counts by the period's universe (average or another measure). — [GDELT Codebook](http://data.gdeltproject.org/documentation/GDELT-Event_Codebook-V2.0.pdf)
- Ghalandari & Ifrim 2020: a regression over article count, span, max pub-date count, max and sum date-mention counts lost to DATEMENTIONCOUNT alone. Similarly, SUPERVISED date selection only slightly beat MENTIONCOUNT. — [Ghalandari & Ifrim 2020](https://arxiv.org/abs/2005.10107)
- Martschat & Markert 2018: the date-reference term is added **unweighted** to the objective and still improved date F1. — [Martschat & Markert 2018](https://ar5iv.arxiv.org/html/1810.07949)
- Petrović 2010: a lexicographic or gated combination (filter on entropy, then rank by users) was significantly better than either signal alone. — [Petrović et al. 2010](https://aclanthology.org/N10-1021.pdf)
- Kleinberg: burst weight is a log-likelihood-ratio sum. It is already on a log scale and additive over days. — [Kleinberg 2002](https://www.cs.cornell.edu/home/kleinber/bhs.pdf)

### Inferences
- Count-based signals are heavy-tailed: a president's biggest event can have 500 articles, a rare entity's 3. Put them on a log scale (log1p) before combining. Otherwise the volume term swamps diversity and burst.
- A **multiplicative** form, log volume × diversity factor × burst factor, has a property the additive form lacks: a cluster with zero diversity (one outlet) or zero burst (a routine day) is pushed down rather than rescued by a large volume. This matches the gate-then-rank result in Petrović.
- **Rank fusion** (e.g. Reciprocal Rank Fusion, Σ 1/(60 + rank_i)) avoids picking weights and is robust to scale mismatch. It is a reasonable fallback when the components cannot be calibrated. No news-salience source using RRF was found; this is an inference from general IR practice.

### Gaps
- No published production weights for volume vs diversity vs burst were found.

## 5. Per-entity vs global baselines; prolific vs rare entities

### Takeaway
Use **relative-to-entity** burst baselines (the entity's own share of daily volume), **absolute floors** for minimum coverage (Event Registry's `minArticlesInEvent`, ≥ 2 independent outlets), and **top-k per period with one-per-day suppression** (CLUST) to set timeline density. Prolific entities then get their few biggest moments per week. Rare entities get every cluster that clears the absolute floor, because for them any covered event is a key moment.

### Cited Findings
- Kleinberg's batched model sets p0 = R/D, the entity's overall fraction of documents. Burst states are multiples of *that entity's* base rate, so bursts are relative to each term's own baseline by construction. — [Kleinberg 2002](https://www.cs.cornell.edu/home/kleinber/bhs.pdf)
- Event Registry gives the user an absolute floor ("minimum event coverage" / `minArticlesInEvent`). — [Leban et al. 2014](https://archives.iw3c2.org/www2014/proceedings/companion/p107.pdf); [Events API profile](https://apis.io/apis/event-registry/event-registry-events-api/)
- TLS systems select the **top-l** dates or clusters, with l set by the target timeline length, plus one cluster per date. — [Ghalandari & Ifrim 2020](https://arxiv.org/abs/2005.10107)
- Ghalandari & Ifrim: topics with many articles and many publication dates are harder ("highly popular topics are harder to summarize"), and count signals cluster around important dates. — [Ghalandari & Ifrim 2020](https://arxiv.org/abs/2005.10107)
- Google ranks source importance relative to topic (the "percentage of documents from the source which match the subject matter"), a per-topic rather than global normalisation. — [US7568148B1](https://patents.google.com/patent/US7568148)

### Inferences
- **Prolific entity** (president, about 300 entity-central articles a day). Raw volume says every day is a key moment, and the global-baseline z-score is always high. Rank by burst relative to the entity's own NB baseline plus retrospective date mentions. Show top-k per ISO week (e.g. k = 3) after one-per-day suppression.
- **Rare entity** (a few articles a month). Baselines are near zero, so every article looks bursty and z/Poisson scores explode. Burst carries little information here. Rely on absolute floors (≥ 2 independent outlets, or ≥ 1 outlet with a retrospective mention) and show everything that passes, capped at top-k per month.
- **One formula for both.** Use Bayesian shrinkage of the entity's baseline toward a global prior: p̂_e = (r_e + α·p_global) / (D + α), with α a pseudo-count in documents. Rare entities then fall back to the global rate instead of a degenerate zero, and prolific entities are dominated by their own data. This is standard empirical-Bayes practice, not taken from a news-specific source.
- A **percentile within the entity** (salience rank / number of clusters) combined with an **absolute floor** is easier to explain than a single global threshold.

### Gaps
- No published system was found describing per-entity timeline salience for entities of very different prominence. The approach above is synthesised from Kleinberg's per-term baseline, Event Registry's floor and TLS top-l.

## 6. Known pitfalls

### Takeaway
Volume is biased toward scheduled or recurring stories, templated list or wrap articles, single-outlet flooding, syndication, and weekday or crawl-volume swings. Each has a cited or easily derived counter: normalise by total daily volume, collapse duplicates, use effective outlets, apply an entropy/template filter, use retrospective date mentions, and apply one-per-day suppression.

### Cited Findings
- Count signals mis-select neighbouring dates ("a 'correct' date is often surrounded by other, 'incorrect' dates with similarly strong signals"). Automatic timelines over-produce adjacent dates covering the same event. — [Ghalandari & Ifrim 2020](https://arxiv.org/abs/2005.10107)
- CLUST "often merges articles from close dates together that would belong to separate events", a cluster-granularity pitfall. — [Ghalandari & Ifrim 2020](https://arxiv.org/abs/2005.10107)
- Low-entropy (repetitive) threads are mostly spam or junk; filtering at H < 3.5 lifted AP from 24.5 to 34.0. — [Petrović et al. 2010](https://aclanthology.org/N10-1021.pdf)
- The universe of documents varies over time, so raw counts must be normalised. — [GDELT Codebook](http://data.gdeltproject.org/documentation/GDELT-Event_Codebook-V2.0.pdf)
- Multiple mentions per document inflate NumMentions relative to NumArticles and NumSources. — [GDELT Codebook](http://data.gdeltproject.org/documentation/GDELT-Event_Codebook-V2.0.pdf)
- Event type does not equal instance magnitude: GoldsteinScale gives a 10-person riot and a 10,000-person riot the same score. — [GDELT Codebook](http://data.gdeltproject.org/documentation/GDELT-Event_Codebook-V2.0.pdf)
- Third-party analysis says some of Google's patented metrics favour large publishers. — [Contently 2013](https://contently.com/2013/06/12/what-publishers-can-learn-from-googles-patented-news-article-rankings/) (secondary)
- Event Registry uses the average article date rather than the earliest, to resist misassigned old articles. The same reasoning applies to dating a cluster's key moment. — [Leban et al. 2014](https://archives.iw3c2.org/www2014/proceedings/companion/p107.pdf)

### Inferences
- **Scheduled or recurring news** (monthly BI rate decisions, BPS inflation releases, weekly cabinet meetings, daily IHSG/rupiah wraps) gets high volume and many outlets every cycle. Counters:
  - (a) burst relative to the entity's baseline discounts the routine;
  - (b) retrospective date-mention count rewards only the instances people later refer back to;
  - (c) a periodicity check down-weights clusters with near-identical title templates recurring at a fixed interval.
- **Market-wrap and list articles** (e.g. "10 saham top gainers", daily stock lists) mention many entities without being about them. Require entity centrality (already in the design) and down-weight clusters with low lexical entropy or templated titles (Petrović-style entropy gate).
- **One outlet flooding** (live-blog style "update" pieces, 10+ rewrites by one portal): use D_eff or a per-outlet cap; never count raw articles.
- **Weekday effects and crawl gaps.** Indonesian portals publish less on weekends, and the crawl had outage days (e.g. the owner's 2026-09-27 07:00 run was lost). Dividing by total daily corpus volume d_t, as in Kleinberg's binomial and GDELT's advice, removes both.
- **Event-date vs publication-date mismatch.** Previews ("akan", agenda pieces) and retrospectives attach to the wrong day if the cluster is dated by publication. CLUST and Event Registry date a cluster by its most-mentioned date, and only when that date is frequent enough.

### Gaps
- No quantitative study of scheduled-news bias in salience ranking was found.

## 7. Recommended salience formula for this setting

### Takeaway
Score each entity-cluster as **log-volume of independent reports × outlet-diversity factor × (1 + entity-relative burst) × (1 + retrospective date-mention bonus)**. Gate it with absolute floors, apply one-moment-per-day suppression, then keep the top k per period per entity. Every component traces to a cited mechanism above. The weights and thresholds below are starting defaults to tune on a labelled sample, not published values.

### Cited Findings (justification per component)
- Count independent canonical reports, earliest copy canonical — [US7568148B1](https://patents.google.com/patent/US7568148); [Event Registry skipDuplicates](https://github.com/EventRegistry/event-registry-node-js/wiki/Searching-for-articles)
- Distinct contributors over raw size, plus an entropy gate — [Petrović et al. 2010](https://aclanthology.org/N10-1021.pdf)
- Burst as a binomial log-likelihood ratio against the entity's own base rate within total daily volume (s = 2, γ = 1) — [Kleinberg 2002](https://www.cs.cornell.edu/home/kleinber/bhs.pdf)
- Normalise counts by the period's universe — [GDELT Codebook](http://data.gdeltproject.org/documentation/GDELT-Event_Codebook-V2.0.pdf)
- Date-reference count as the strongest unsupervised cluster ranker; cluster date = most-mentioned date — [Ghalandari & Ifrim 2020](https://arxiv.org/abs/2005.10107); [Martschat & Markert 2018](https://ar5iv.arxiv.org/html/1810.07949)
- Top-l selection with one cluster per date — [Ghalandari & Ifrim 2020](https://arxiv.org/abs/2005.10107)
- Minimum coverage floor — [Event Registry minArticlesInEvent](https://apis.io/apis/event-registry/event-registry-events-api/)
- Rolling-baseline k = 10 windows as a simple alternative — [Buntain et al.](https://ar5iv.labs.arxiv.org/html/1508.00488)

### Inferences: the concrete recipe (defaults to tune)

For entity e, cluster c (articles where e is central), corpus total d_t per day:

1. **Collapse duplicates.** Within c, merge articles whose title+lead are near-duplicates. Use MinHash Jaccard ≥ 0.8, or a cosine ≥ 0.9 on the existing L1 MiniLM embedding (threshold to be measured). Keep the earliest as canonical. n_o = canonical articles from outlet o (optionally per media group).
2. **Volume.** V = Σ_o min(n_o, 3), so one outlet adds at most 3.
3. **Diversity.** D_eff = exp(−Σ_o p_o ln p_o), with p_o = n_o / Σ n_o. Diversity factor F_div = D_eff / (D_eff + 1), which saturates: 1 outlet → 0.5, 3 → 0.75, 9 → 0.9.
4. **Burst.** Let t* be the cluster's peak day (or its 3-day window), r = entity-central canonical articles on t*, and d = d_{t*}. Baseline share:

   p̂_e = (r_e,28d + α·p_global) / (D_28d + α)

   over the trailing 28 days excluding the cluster's ±1 days, with α = 2,000 documents (about 0.7 days of corpus) and p_global = the median entity share.

   B = max(0, ln Binom(r; d, s·p̂_e) − ln Binom(r; d, p̂_e)) with s = 2. This is Kleinberg's two-state per-day weight; sum it over the cluster's days if it spans several. Squash: F_burst = 1 + ln(1 + B).

   (Alternative: B = −log10 P(X ≥ r | NegBin(mean = d·p̂_e, dispersion φ fitted per entity)).)
5. **Retrospective importance.** M = number of distinct outlets in the *rest of the archive* (articles published ≥ 2 days after the cluster ends) that mention the cluster date or that are linked to the cluster by entity+embedding similarity. Factor F_ret = 1 + ln(1 + M). This is the TLS date-mention signal. It is only partially available for clusters in the last few days, so do not penalise recent clusters for M = 0.
6. **Salience.** S = ln(1 + V) × F_div × F_burst × F_ret.
7. **Gates (absolute floors).** Require distinct outlets ≥ 2, or (distinct outlets = 1 and M ≥ 1). Require V ≥ 2. Drop clusters whose lexical entropy is in the bottom ~5% of all clusters, or whose titles match a recurring template (wrap or list articles).
8. **Selection.**
   - Date each cluster by its most-mentioned date if that date covers ≥ 30% of the cluster's date mentions, else by its median publication date.
   - Apply non-maximum suppression: keep at most one cluster per entity per day, as CLUST does, and merge or suppress clusters within ±1 day whose centroid cosine is ≥ 0.8.
   - Then keep, per entity, the top k = 3 per ISO week *and* everything above the entity's 90th-percentile S, capped at about 12 per month.

   Rare entities effectively show every cluster that passes the gates. Prolific entities show their weekly peaks.

Why multiplicative: a 1-outlet flood gets F_div = 0.5 and a routine day gets F_burst ≈ 1, so neither can ride on volume alone. This mirrors Petrović's gate-then-rank result. The log on V keeps a president's 500-article day from being 100× a 5-article event.

### Gaps
- None of the numeric defaults in steps 1–8 (caps of 3, α = 2,000, 28-day window, k = 3, 90th percentile, similarity cut-offs) come from a published news-salience system. They are reasoned starting points.
- Per this project's ADR-035 workflow, they should be measured on dev draws in an experiment, against a judge panel at the Wilson bound, before a build ticket fixes them.
- No source evaluates the relative contribution of burst vs diversity vs retrospective mentions on *entity* timelines specifically. An ablation on this corpus is the only way to set weights.

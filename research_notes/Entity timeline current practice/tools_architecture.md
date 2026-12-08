# Open-source tools and practitioner architectures for news story clustering (2022-2026), and their failure modes

Scope note: research done 2026-11-24 for a per-entity "key moments" timeline (Indonesian aggregator, ~3k articles/day, ~30 portals, nightly job, cheap but rate-limited LLM, worst failure = a cluster mixing two events). Package versions and Python support were read directly from the PyPI JSON API and GitHub API on 2026-11-24. The project's own venv was checked with `pip list` on the same day (Python 3.9; installed: faiss-cpu 1.11.0, sentence-transformers 5.1.2, scikit-learn 1.6.1, scipy 1.13.1, networkx 3.2.1, numpy 2.0.2, torch 2.8.0). That local check has no URL and is cited as "[local venv pip list]".

## (a) Open-source libraries/repos for clustering news into stories and tracking them, and their fit for Python 3.9 + Postgres + FAISS

### Takeaway
The current releases of almost every relevant library have dropped Python 3.9: BERTopic, river, hdbscan, fast_hdbscan, faiss-cpu, sentence-transformers, umap-learn, scikit-learn, text-dedup and networkx all now require 3.10 or newer. The stack can still be built, from pinned older releases plus what is already in the venv:
- scikit-learn 1.6.1 provides HDBSCAN and complete/average-linkage agglomerative clustering.
- scipy provides Hungarian matching.
- faiss provides kNN.
- sentence-transformers 5.1.2 provides `community_detection`.
- datasketch 2.0.0 (still >=3.9) provides MinHash LSH.

The ready-made "story clustering" repos are either research code that is no longer maintained (Priberam 2022, news-tls 2020) or front ends whose clustering is not public (Kagi kite-public).

### Cited Findings

**Kagi News / kite**
- Kagi News publishes once per day, around noon UTC, from "thousands of community curated RSS feeds", and reads RSS rather than scraping sites. The blog post gives no clustering details — [Kagi blog](https://blog.kagi.com/kagi-news); [Nieman Lab](https://www.niemanlab.org/2025/10/kagi-news-is-an-ai-powered-app-for-keeping-up-with-the-world/).
- `kagisearch/kite-public` holds the web app, the community feed list (`kite_feeds.json`) and media metadata:
  - the front end is MIT, and the `kite.json` data it reads is CC BY-NC;
  - the front end only reads processed output from Kagi's API, so clustering happens server-side and is not open source — [awesome.ecosyste.ms listing](https://awesome.ecosyste.ms/projects/github.com%2Fkagisearch%2Fkite-public); [GitHub kagisearch](https://github.com/kagisearch).
  - GitHub API: licence MIT, last push 2026-10-19, about 1,100 stars, not archived — [GitHub repo](https://github.com/kagisearch/kite-public).
  - The mintlify.wiki docs are a third-party mirror, so treat them with caution.

**Priberam/news-clustering (Miranda et al., EMNLP 2018)**
- It is an online, multilingual stream clustering system that forms monolingual and crosslingual story clusters — [ACL Anthology D18-1483](https://preview.aclanthology.org/teach-a-man-to-fish/D18-1483); [arXiv 1809.00540](https://arxiv.org/pdf/1809.00540).
- Follow-up work (Santos, Mendes, Miranda, 2022) models clustering as a set of linear classifiers and merges closely related clusters online — [arXiv 2204.13418](https://arxiv.org/pdf/2204.13418).
- The repo is a Python re-implementation. It ships a dataset with features already extracted plus pre-trained models, because "the feature extraction and SVM training code are proprietary" — [GitHub README](https://github.com/Priberam/news-clustering).
- GitHub API: licence NOASSERTION (a custom LICENSE file), last push 2022-05-02, 41 stars — [GitHub](https://github.com/Priberam/news-clustering).

**news-tls (complementizer)**
- This is the timeline-summarisation dataset and code from Gholipour Ghalandari & Ifrim (2020) — [arXiv 2005.10107](https://arxiv.org/abs/2005.10107).
- GitHub API: MIT, last push 2020-11-17, 41 stars, and it is not on PyPI — [GitHub](https://github.com/complementizer/news-tls).

**Story Forest**
- I found no public code release (see Gaps).

**BERTopic**
- Two incremental modes:
  - `.partial_fit` mirrors scikit-learn and cannot be used after `.fit`. It needs components that have their own `.partial_fit`.
  - `.merge_models`, added in v0.16.0 (Nov 2023), merges separately fitted models. A `min_similarity` argument controls which topics are treated as new — [BERTopic online docs mirror](https://huggingface.co/kisejin/TopicModelingRepo/blob/main/BERTopic/docs/getting_started/online/online.md); [merge docs mirror](https://huggingface.co/kisejin/TopicModelingRepo/blob/main/BERTopic/docs/getting_started/merge/merge.md); [changelog mirror](https://huggingface.co/kisejin/TopicModelingRepo/blob/main/BERTopic/docs/changelog.md).
- A 2025 paper calls the merge approach "pseudo-online": it merges topic models sequentially by comparing topic embeddings — [arXiv 2504.07711](https://arxiv.org/html/2504.07711v2).
- Python support: the latest is 0.17.4 (2025-12-03), which requires >=3.10. The last release allowing 3.9 is 0.17.3 (2025-07-08). MIT; repo active (push 2026-11-14) — [PyPI](https://pypi.org/project/bertopic/); [GitHub](https://github.com/MaartenGr/BERTopic).

**river (DenStream, DBSTREAM, CluStream)**
- Latest 0.27.0 (2026-11-13) requires >=3.11. The last 3.9-compatible release is 0.21.2 (2024-07-09), which has cp39 wheels. BSD-3, active — [PyPI](https://pypi.org/project/river/); [GitHub](https://github.com/online-ml/river).

**HDBSCAN and fast_hdbscan**
- `hdbscan`: latest 0.8.44 requires >=3.10. 0.8.42 (2026-03-27) has no Python floor declared, but I saw no cp39 wheel, so it may need a source build. BSD-3 — [PyPI](https://pypi.org/project/hdbscan/).
- `fast_hdbscan`: latest 0.3.4 requires >=3.10; the last 3.9-compatible release is 0.2.2 (2025-03-19). BSD-2 — [PyPI](https://pypi.org/project/fast_hdbscan/); [GitHub](https://github.com/TutteInstitute/fast_hdbscan).
- scikit-learn: latest 1.9.1 requires >=3.11; the last 3.9 release is 1.6.1, which is already in the venv [local venv pip list] — [PyPI](https://pypi.org/project/scikit-learn/).

**leidenalg / igraph**
- `leidenalg` 0.12.0 (2026-05-24) still allows >=3.7, but it is GPL-3.0 — [PyPI](https://pypi.org/project/leidenalg/); [GitHub](https://github.com/vtraag/leidenalg).
- `igraph` 1.0.0 allows >=3.9 and has cp39 wheels. GPL — [PyPI](https://pypi.org/project/igraph/).

**faiss**
- `faiss-cpu`: latest 1.16.0 requires >=3.10. The last 3.9 release is 1.13.0 (2025-11-17); the venv has 1.11.0. MIT — [PyPI](https://pypi.org/project/faiss-cpu/).

**sentence-transformers `community_detection`**
- Signature: `community_detection(embeddings, threshold=0.75, min_community_size=10, batch_size=1024)`. It returns communities largest first, and the first member of each is the central point — [sbert.net util docs](https://sbert.net/docs/package_reference/util.html).
- The docs describe it as fast, handling 50k sentences in under 5 s — [sbert.net clustering example](https://sbert.net/examples/applications/clustering).
- With a low threshold on embeddings whose similarities fall in a narrow band (ada-002 at 0.5), a user saw the run hang and everything merge into one group — [OpenAI community thread](https://community.openai.com/t/ada-embeddings-with-fast-clustering/257714).
- Python support: latest 6.3.0 requires >=3.10. The last 3.9 release is 5.1.2, which is what the venv has. Apache-2.0 — [PyPI](https://pypi.org/project/sentence-transformers/).

**datasketch (MinHash LSH), simhash, text-dedup**
- `datasketch` 2.0.0 (2026-07-05) still allows >=3.9. MIT, active — [PyPI](https://pypi.org/project/datasketch/); [GitHub](https://github.com/ekzhu/datasketch).
- `simhash` 2.1.2, last released 2022-03-03. MIT, no Python floor declared — [PyPI](https://pypi.org/project/simhash/).
- `text-dedup`: latest 0.4.1 requires >=3.12; the last 3.9 release is 0.3.1 (2023). Apache-2.0 — [PyPI](https://pypi.org/project/text-dedup/).

**GDELT tools**
- `gdeltdoc` 1.12.0 requires >=3.10. It is a client for GDELT's API, not a clustering library — [PyPI](https://pypi.org/project/gdeltdoc/); [GitHub](https://github.com/alex9smith/gdelt-doc-api).

**Others**
- networkx: latest 3.7 requires >=3.12; the venv has 3.2.1, the last 3.9 release — [PyPI](https://pypi.org/project/networkx/).
- umap-learn: 0.5.12 is the last 3.9 release — [PyPI](https://pypi.org/project/umap-learn/).

**2024-2026 GitHub projects for LLM-assisted story clustering** (small, single-author, but described in detail)
- `kamoras/civitas` PR #1011 is precision-first clustering:
  - Complete-linkage clustering inside a day-centred window, on headline + the first 200 characters of the description.
  - The cut is calibrated on 553 hand-judged pairs (115 same-event, 438 different-event) as the lowest cut where no different-event pair merges. The result was cut 0.73, AUC 0.857, with only 16 of 115 same-event pairs merged.
  - A shared-entity gate "added nothing".
  - Replaying 99 hourly runs, clusters that mixed events fell from 10 to 0 — [GitHub PR](https://github.com/kamoras/civitas/pull/1011).
- `mdtahsinsharif/ai-news-agent` PR #1 uses an LLM for the uncertain cases:
  - It assigns an article to the nearest story centroid at a base threshold of 0.80.
  - In a "gray zone" of 0.72-0.85, an LLM (gemini flash-lite) decides; if the LLM is unavailable, 0.80 is the fallback.
  - Story merges below 0.85 are LLM-verified, and a table remembers rejected pairs.
  - It is resumable at the daily quota.
  - A bug it fixed: the story embedding was effectively the first headline only, so most stories stayed at one article — [GitHub PR](https://github.com/mdtahsinsharif/ai-news-agent/pull/1).
- `FPI-TW/daily-insights` PR #97 adds event clustering with merge and split. It follows merge links to the surviving event, re-checks similarity under a lock and logs every merge or split. The text is mostly Chinese, and I did not open it — [GitHub PR](https://github.com/FPI-TW/daily-insights/pull/97).
- `SegoCode/NewsBucket` groups RSS items with an LLM and keeps only stories covered by at least two outlets — [GitHub](https://github.com/SegoCode/NewsBucket).

### Inferences
- **The minimal dependency set is mostly already installed.** For this stack, the venv already has nearly everything:
  - scikit-learn 1.6.1: `AgglomerativeClustering(linkage="complete"|"average")` with a distance threshold, plus `sklearn.cluster.HDBSCAN`;
  - scipy: `linear_sum_assignment` for Hungarian ID matching;
  - faiss: kNN candidate graphs;
  - sentence-transformers 5.1.2: `util.community_detection`.
  - The only addition worth making is `datasketch` (MIT, 3.9-compatible), for syndication and near-duplicate detection.
- **Version pinning is a real cost.** BERTopic (pin 0.17.3), river (pin 0.21.2), fast_hdbscan (pin 0.2.2) and UMAP add Python-3.9 pinning cost and a whole topic-model abstraction. That abstraction is the wrong grain: topics, not events.
- **Licensing.** leidenalg/igraph are GPL, which is a consideration if the code is ever distributed; for a private single-user tool it is likely fine.
- **Precision-first is the closest public match to this goal.** The civitas calibration (zero merged different-event pairs, then maximise recall) fits a "never mix two events" objective better than any library's default. The project's newsletter already moved from DBSCAN, which chained, to average linkage (SYS-40 in CLAUDE.md), which is consistent with this.

### Gaps
- Story Forest (Liu et al.): no official code repository was found in this search.
- "newsclusters": nothing identifiable was found.
- Kagi's server-side clustering algorithm is not public. Only the front end and feed lists are open.
- The Priberam LICENSE terms were not read; the GitHub API reports "NOASSERTION".
- I did not verify whether `hdbscan` 0.8.42 builds from source on Windows Python 3.9 (no cp39 wheel was seen).

## (b) Practitioner reports: nightly-batch vs incremental architectures and real failure modes

### Takeaway
The public, detailed practitioner reports are mostly from NewsCatcher, the "cheap models" DEV write-up, GDELT and small GitHub projects; I found nothing equivalent from the big media companies (see Gaps). Three patterns recur:
- **Pipeline shape:** embeddings plus an ANN index do the bulk assignment, a periodic merge pass fixes order dependence, and the LLM is used only for multi-article stories or uncertain cases.
- **Syndication:** counted separately, with MinHash or headline normalisation.
- **Hot entities:** they create mega-clusters under entity grouping, and mixed-event clusters under loose embedding thresholds.

### Cited Findings

**NewsCatcher**
- Clustering method:
  - It builds a graph from pairwise cosine similarity of article embeddings and groups it with Leiden community detection. The docs say Leiden "produces more stable and accurate clusters than the previous density-based method".
  - The default `clustering_threshold` is 0.7.
  - Embeddings are computed at indexing time — [NewsCatcher docs](https://www.newscatcherapi.com/docs/news-api/guides-and-concepts/clustering-news-articles).
- Embedding model change (a backfill/migration lesson):
  - Articles before 2026-01-01 use multilingual-e5-large; from 2026-01-01 they use Qwen3-Embedding-0.6B on title+content.
  - "The two date ranges use incompatible embedding spaces", so a request spanning both is rejected — [NewsCatcher docs](https://www.newscatcherapi.com/docs/news-api/guides-and-concepts/clustering-news-articles).
- Clustering runs per result page, so related articles split across pages can land in separate clusters — [NewsCatcher docs](https://www.newscatcherapi.com/docs/news-api/guides-and-concepts/clustering-news-articles).
- Dedup is a separate operation with a higher threshold than clustering — [NewsCatcher docs](https://www.newscatcherapi.com/docs/news-api/guides-and-concepts/clustering-news-articles).
- A NewsCatcher blog post, via the search summary and not fetched, recommends a MinHash pass at Jaccard about 0.8 for syndicated copies before embedding clustering — [NewsCatcher search result](https://www.newscatcherapi.com/blog-posts/nlp-enrichment-news-api). This is unverified.
- The breaking-news endpoint groups recent articles, then checks for publication spikes and multi-publisher coverage, with an AI step confirming the event — [NewsCatcher breaking news docs](https://www.newscatcherapi.com/docs/news-api/guides-and-concepts/breaking-news).

**"Clustering the news with cheap models" (DEV, 2025-26)**
- Architecture: incremental single pass. Each article is compared with the nearest story centroids in an HNSW index; stale stories are excluded; it joins the best match if a rule passes, otherwise a new story starts.
- Centroids are running means. The squared centroid norm equals the mean pairwise similarity, so it gives a free cohesion signal.
- A periodic centroid-to-centroid merge pass over recently changed stories folded 529 stories in a two-day window — [DEV Community](https://dev.to/divoto/clustering-the-news-with-cheap-models-a-measured-look-at-embeddings-online-centroids-and-entity-4hbf).
- Measured separation on a 2,500-article sample:
  - own story: median 0.88, 5th percentile 0.77;
  - nearest *other* story: median 0.73, 95th percentile 0.86;
  - 3.4% of nearest-other similarities are at or above the median own-story similarity.
  - The author's conclusion: "a single global threshold cannot separate the classes cleanly" — [DEV](https://dev.to/divoto/clustering-the-news-with-cheap-models-a-measured-look-at-embeddings-online-centroids-and-entity-4hbf).
- Output and timing: 51,842 articles became 34,929 stories. 86% of stories are single articles. The size tail follows roughly a power law (exponent about 2.42), and the largest story had 409 articles. 50% of a story's articles arrive by 6.6 h and 90% by 48 h — [DEV](https://dev.to/divoto/clustering-the-news-with-cheap-models-a-measured-look-at-embeddings-online-centroids-and-entity-4hbf).
- Failure modes reported:
  - order dependence: early articles found parallel stories, which the merge pass handles;
  - centroid drift in old, large stories: the author's hypothesis, untested;
  - unbounded growth, handled by aging stories out and by "chaptering" continuing coverage;
  - a Postgres planner regression: after a stats refresh, vector search plus a date filter became a sequential scan (milliseconds to over 2 s). The fix was a pure top-200 ANN query, with time and business rules applied in application code — [DEV](https://dev.to/divoto/clustering-the-news-with-cheap-models-a-measured-look-at-embeddings-online-centroids-and-entity-4hbf).
- Syndication:
  - independent sources are counted as min(distinct publishers, distinct normalised headlines);
  - 20% of 3,252 multi-publisher stories had fewer independent sources than publishers;
  - 13.6% collapsed to a single report — [DEV](https://dev.to/divoto/clustering-the-news-with-cheap-models-a-measured-look-at-embeddings-online-centroids-and-entity-4hbf).
- LLM use and evaluation:
  - the LLM runs only on stories with two or more articles (9.2% of articles), using a small model with strict structured output;
  - rule changes are replayed on stored article windows;
  - every create, add and merge is logged per story — [DEV](https://dev.to/divoto/clustering-the-news-with-cheap-models-a-measured-look-at-embeddings-online-centroids-and-entity-4hbf).
- Entity extraction:
  - it captures roles (subject vs mention; event place vs reacting place);
  - resolution goes gazetteer/Wikidata → type filter → abstain when ambiguous;
  - 81% of entities appear in only one story, and the top 1% hold 16.6% of mentions — [DEV](https://dev.to/divoto/clustering-the-news-with-cheap-models-a-measured-look-at-embeddings-online-centroids-and-entity-4hbf).

**GDELT (2021, just outside the window but a practitioner source)**
- Clustering produced "seemingly random and uninterpretable" mixes. One cluster combined Covid vaccines, a Belarus dissident arrest, Douyin Pay and lithium batteries.
- Entity grouping rarely mixes unrelated stories but merges storylines: Biden's domestic agenda landed with his G-7 and Putin meetings.
- A major news service grouped nearly all Obama coverage under one heading, a mega-cluster driven by a common entity — [GDELT blog](https://blog.gdeltproject.org/?p=14006).

**Europe Media Monitor (JRC)**
- EMM groups news into daily clusters per language and links clusters over time into "stories". This is a batch-daily-then-link architecture — [JRC publication](https://publications.jrc.ec.europa.eu/repository/handle/JRC46168).
- A recent JRC item covers cross-lingual clustering of news stories with embedding-based community detection; only the title was seen — [JRC144479](https://publications.jrc.ec.europa.eu/repository/handle/JRC144479).
- A JRC SemEval 2022 paper used LASER embeddings and states that EMM collects about half a million articles a day in more than 80 languages — [ACL 2022.semeval-1.166](https://aclweb.org/anthology/2022.semeval-1.166.pdf).

**AWS (FSI)**
- A near-real-time pipeline that embeds with Titan, clusters with DBSCAN and sweeps eps from 0.01 to 0.3, from the search summary. The page body could not be fetched, so the details are unverified — [AWS blog](https://aws.amazon.com/blogs/industries/near-real-time-news-clustering-and-summarization-for-fsi/).

**Academic but practitioner-adjacent**
- Nicholls & Bright build "story chains": information-retrieval pair similarity, then network clustering, on 61,864 articles — [OII](https://www.oii.ox.ac.uk/understanding-news-story-chains-using-information-retrieval-and-network-clustering-techniques/).

### Inferences
- **Nightly batch versus incremental.** A nightly batch over a trailing window (for example the last 3-7 days at ~3k/day, so 10-20k vectors) is cheap enough to recluster from scratch each night with exact complete or average linkage. This avoids the order dependence that the incremental systems need merge passes for. The cost is that IDs must be carried across runs (see c).
- **One threshold will mix events at the boundary.** The DEV separation data (nearest-other 95th percentile 0.86 versus own-story 5th percentile 0.77, on their embedding model) suggests any single cosine cut will mix events at the margin. The defensible pattern is:
  - a strict linkage cut, calibrated so that no judged different-event pair merges (civitas);
  - plus an LLM check only in a gray band (ai-news-agent);
  - plus time windows.
- **Hot entities.** For a per-entity timeline, GDELT's Obama mega-cluster warning applies directly. Grouping "all articles mentioning entity X" is a candidate pool, not a story; clustering must still split it by event.

### Gaps
- I found no public engineering write-ups from BBC News Labs, The Guardian, Sky News Labs, Feedly Leo, Inoreader, Signal AI, Meltwater, Bloomberg, Yahoo, Ground News or Perigon on story clustering in the 2022-2026 window. The searches returned nothing primary; this is a sign they are not published, not evidence of how those companies do it.
- Kagi's backend clustering, batch cadence internals and failure handling are not described publicly (only "once per day around noon UTC").
- The AWS post body and NewsCatcher's dedup blog were not fetched successfully, so their specifics (eps sweep, MinHash 0.8) come only from search summaries.

## (c) Cluster ID stability across nightly recomputation

### Takeaway
I found no canonical library for this. Public implementations do one of three things:
- match each new cluster to the old one with the highest member overlap (Jaccard), using greedy one-to-one or Hungarian assignment above a floor of about 0.3;
- key clusters by a content hash, with an overlap fallback;
- warm-start community detection from the previous partition.

They also never reuse retired IDs.

### Cited Findings
- `fakechris/obsidian_vault_pipeline` PR #531: each new community inherits the ID of the previous community it overlaps most (member Jaccard ≥ 0.3, greedy one-to-one, deterministic ties). A persisted high-water mark ensures retired IDs are never reused — [GitHub PR](https://github.com/fakechris/obsidian_vault_pipeline/pull/531).
- `ronmkr/graph_fy` issue #30 (a proposal, not shipped): seed Leiden/Louvain with the previous partition, then use the Hungarian algorithm on node overlap to keep community IDs and slugs stable — [GitHub issue](https://github.com/ronmkr/graph_fy/issues/30).
- `ElDavoo/tongfang-gm7mg7p-re` issue #274 and PR #298: IDs based on rank changed meaning whenever ranking shifted. The fix keys a cluster by a content-derived key and falls back to best Jaccard against the membership last seen under that key — [issue #274](https://github.com/ElDavoo/tongfang-gm7mg7p-re/issues/274); [PR #298](https://github.com/ElDavoo/tongfang-gm7mg7p-re/pull/298).
- Cluster-stability literature matches reference and new clusters with Hungarian or greedy assignment, then scores per-cluster Jaccard, with above about 0.75 often read as "highly stable" — [metricgate docs](https://metricgate.com/docs/cluster-stability-assessment/); [ResearchGate, single-cell Jaccard stability](https://www.researchgate.net/publication/346593148_Evaluating_Single-Cell_Cluster_Stability_Using_The_Jaccard_Similarity_Index).
- FPI-TW daily-insights follows merge links to the surviving event, a redirect or tombstone pattern, and logs merges and splits — [GitHub PR](https://github.com/FPI-TW/daily-insights/pull/97).
- The incremental systems keep IDs stable by construction, because an article is attached to an existing story ID and merges fold one story into another — [DEV](https://dev.to/divoto/clustering-the-news-with-cheap-models-a-measured-look-at-embeddings-online-centroids-and-entity-4hbf); [ai-news-agent PR](https://github.com/mdtahsinsharif/ai-news-agent/pull/1).

### Inferences
- **Recipe for caching LLM labels per moment.** After each nightly recluster:
  1. Build the overlap matrix between new clusters and the previous night's clusters on shared `article_id`s.
  2. Run `scipy.optimize.linear_sum_assignment` on −Jaccard (already in the venv).
  3. Accept matches above a floor (for example 0.5).
  4. Mint new IDs from a sequence that is never reused.
  5. Record unmatched old IDs as split or merged, pointing to their successors.
- **Anchored assignment.** Freeze "settled" moments (no new articles for N days) and assign new articles only against them. This makes old IDs immutable, so the matching applies only to the active window.
- **Label cache.** The cache key should be (moment_id, member-set hash). A label is reused when the member set is unchanged, or changed below a small delta, and is regenerated otherwise. That way a matched ID never carries a stale label after a large membership change.

### Gaps
- I found no production news-company write-up describing how it keeps story IDs stable across full reclusters. The evidence is small GitHub projects and stability-evaluation literature.

## (d) Testing and monitoring practices (drift, largest-cluster alarms, QA sampling)

### Takeaway
The practices that are actually documented:
- replaying stored windows when rules change;
- per-story event logs (create, add, merge);
- calibration sets of hand-judged same-event and different-event pairs, with a "zero chimera" constraint enforced in tests;
- tracking cohesion via centroid norm;
- watching the size distribution's tail.

No source documents an explicit "largest-cluster alarm".

### Cited Findings
- DEV write-up:
  - rule changes are replayed on stored windows, and every creation, addition and merge is logged per story;
  - extraction precision, recall and F1 are tracked by date;
  - the squared centroid norm works as a cohesion measure;
  - the size distribution is tracked: a power law, largest story 409 — [DEV](https://dev.to/divoto/clustering-the-news-with-cheap-models-a-measured-look-at-embeddings-online-centroids-and-entity-4hbf).
- civitas PR #1011:
  - offline tests cover the calibration hash, the embedded text, the cut at the threshold, order independence and a "chain test";
  - slow tests with the real model check that known mixed-storyline shapes stay apart, and re-measure the zero-chimera constraint;
  - replay over 99 runs;
  - the author states there is no ongoing monitoring plan — [GitHub PR](https://github.com/kamoras/civitas/pull/1011).
- ai-news-agent warns that thresholds set on title-only embeddings "still need recalibrating against the new vectors". A change of embedding input invalidates thresholds — [GitHub PR](https://github.com/mdtahsinsharif/ai-news-agent/pull/1).
- NewsCatcher keeps embedding spaces separate by date range rather than mixing models — [NewsCatcher docs](https://www.newscatcherapi.com/docs/news-api/guides-and-concepts/clustering-news-articles).

### Inferences
Alarms worth running nightly (my synthesis, not sourced as industry practice):
- **Largest cluster:** its size and its share of the window, compared with a trailing p95.
- **Cohesion:** minimum intra-cluster pairwise similarity (complete linkage guarantees a floor) and the centroid norm per cluster.
- **ID churn:** the share of yesterday's IDs that matched at Jaccard ≥ 0.5.
- **Entity concentration:** the number of distinct event types or locations per cluster.
- **Recalibration:** a frozen pair set re-scored whenever the encoder or input text changes.
- **Judge sample:** a fixed-size random draw of multi-article clusters for an LLM-judge "one event?" check. This fits the project's OPS-53 judge-panel convention.

### Gaps
- I found no published drift-alarm thresholds from a production news clustering team.

## (e) Recommendation: minimal dependencies, architecture outline and top failure modes for this setting

### Takeaway
- **Dependencies:** stay on what the venv has (faiss 1.11, sentence-transformers 5.1.2, scikit-learn 1.6.1, scipy) and add only datasketch 2.0.0. Skip BERTopic, river, fast_hdbscan and leidenalg.
- **Clustering:** a nightly recluster of a trailing window per entity (or globally), using precision-first complete or average linkage at a cut calibrated to zero different-event merges.
- **LLM role:** gray-band adjudication only.
- **IDs:** Hungarian/Jaccard carry-forward.
- **Syndication:** collapsed before clustering.

### Cited Findings
- Precision-first complete-linkage cut calibrated on judged pairs eliminated mixed-event clusters in replay (10 → 0), at the cost of low recall (about 14% of same-event pairs merged) — [civitas PR](https://github.com/kamoras/civitas/pull/1011).
- Embeddings plus ANN for the full stream, the LLM only for aggregated stories, and pure ANN queries with business rules applied in code — [DEV](https://dev.to/divoto/clustering-the-news-with-cheap-models-a-measured-look-at-embeddings-online-centroids-and-entity-4hbf).
- An LLM gray band (0.72-0.85) with a fallback threshold, a rejected-pair memory and quota-resumable runs — [ai-news-agent PR](https://github.com/mdtahsinsharif/ai-news-agent/pull/1).
- Correct for syndication before counting sources (20% of multi-publisher stories were inflated) — [DEV](https://dev.to/divoto/clustering-the-news-with-cheap-models-a-measured-look-at-embeddings-online-centroids-and-entity-4hbf). Dedup uses a higher threshold than clustering — [NewsCatcher](https://www.newscatcherapi.com/docs/news-api/guides-and-concepts/clustering-news-articles).
- Entity-only grouping creates mega-clusters around famous entities — [GDELT](https://blog.gdeltproject.org/?p=14006).
- Python 3.9 pins: datasketch 2.0.0 (>=3.9), scipy and scikit-learn 1.6.1 already installed, faiss-cpu ≤1.13.0, sentence-transformers ≤5.1.2 — [PyPI datasketch](https://pypi.org/project/datasketch/); [PyPI faiss-cpu](https://pypi.org/project/faiss-cpu/); [PyPI sentence-transformers](https://pypi.org/project/sentence-transformers/); [local venv pip list].

### Inferences
Architecture outline (my synthesis):
1. **Candidate pool.** Take articles in the window (for example the last 7 days, plus settled moments as anchors) that mention entity E, from `entity_mentions`.
2. **Syndication collapse.** Use datasketch MinHash LSH on body shingles (Jaccard ≥ 0.8) plus normalised-headline equality. Keep one representative and record the others as copies, so they count toward coverage but not as separate sources.
3. **Embedding.** Use the existing stored NEWS_L1 vectors (MiniLM; headline + lead). Thresholds must be calibrated on this exact encoder and input, and re-calibrated if either changes.
4. **Clustering.** Use `AgglomerativeClustering(linkage="complete", metric="cosine", distance_threshold=…)` within a time constraint (for example a maximum span of 3-5 days). Complete linkage bounds every pair's distance, so there is no chaining. Avoid single-linkage, DBSCAN and plain HDBSCAN for the "never mix" goal; DBSCAN already chained in SYS-40.
5. **Gray-band LLM.** Pairs of clusters whose closest-member similarity falls in a band just below the cut go to an LLM "same event?" check, merging only on a confident yes. Cache verdicts by (article-set hash pair), including rejections.
6. **ID carry-forward.** Use Hungarian assignment on Jaccard against the previous night's moments, with a floor, never-reused IDs, and split/merge successor links. Moments with no new articles for N days are frozen.
7. **Labels.** Generate LLM labels only for moments whose member-set hash changed, which keeps rate-limited calls proportional to change.
8. **Alarms.** Track largest-cluster share, minimum intra-cluster similarity, ID match rate, distinct event types per cluster, and a nightly judge-panel sample.

Top failure modes to guard against:
1. **Chaining / transitive merge.** Single-link, DBSCAN or a graph-threshold community joins two events through a bridge article. The guard is complete linkage plus a time-span cap.
2. **Hot-entity mega-cluster.** "Everything about Prabowo" or "everything about BI rate" becomes one moment. The guard is event-level clustering inside the entity pool, plus a size alarm.
3. **The boundary itself.** Near-identical wording about different events, such as two polls of one race or two rallies of one official, scores as one event. The guards are a strict cut, an LLM gray band, and differing numbers or dates as a veto.
4. **Syndication inflation.** Wire copies make one report look like a multi-source moment. The guard is the MinHash collapse before counting.
5. **ID churn after a recluster.** This invalidates cached labels. The guard is Hungarian carry-forward plus freezing.
6. **Encoder or input change silently invalidates thresholds.** The guards are a calibration set and a recorded encoder revision; the project already records `encoder.json` (SYS-61).
7. **Order dependence and fragmentation, if incremental.** One event splits into parallel stories. A nightly full recluster of the window avoids this, or else a merge pass is needed.
8. **Postgres planner regression on vector plus date filters.** The guard is pure ANN queries with filtering in code; FAISS already avoids this.

### Gaps
- None of the cited thresholds (0.73 complete-linkage, 0.80 / 0.72-0.85 gray band, 0.7 Leiden) transfer to the project's MiniLM L1 vectors. They must be measured on this corpus, ideally with the project's judge panel on dev draws, before a build ticket.
- I found no Indonesian-language-specific story clustering practitioner reports.

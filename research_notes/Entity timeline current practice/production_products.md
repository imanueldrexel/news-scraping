# How production news products build story clusters and entity timelines (2024-2026, older items flagged)

Scope note: about 30 searches and fetches, done 2026-11-24. Every product below is sorted into **DOCUMENTED** (paper, patent, API docs, engineering text), **VENDOR CLAIM** (product page, press release or blog with no mechanism) or **PRESS** (a journalist's account). The main finding is negative: almost no consumer news product of 2024-2026 publishes how it clusters. The detailed public descriptions come from three places: older academic or patent material (Event Registry 2014, Google patents 2003-2012), developer API docs (NewsCatcher, Perigon), and academic papers that use GDELT.

## Q1. Google News: Full Coverage, story pages, Top-stories clustering, entity pages

### Takeaway
Google has never published a pipeline description of Full Coverage. Its public statements (2019, 2021) are marketing-level: "story-understanding technology" that maps people, places and things, BERT models that "determine where one story ends and another begins", and "new technology" that detects stories running for days to months. The only mechanism-level material is in patents, mostly older than 2012. They describe incremental clustering in which recent articles stay open to reassignment and older ones are frozen, a periodic full re-cluster, clustering that weighs freshness and source quality, and plotting stories over time.

### Cited Findings
- **VENDOR CLAIM, Dec 11 2019.** Google says it "developed a new story-understanding technology to map the people, places and things involved in a news story, and then draw connections between them". It uses "a variety of machine learning techniques including BERT models" to "determine where one story ends and another begins". It says "clustering results into clearly-defined stories is critical". Matching results are grouped by story, with an "Also in the news" bucket. Ranking inside a story aims to "make more room for high-quality content" beyond the most recent and to include more diverse sources. No signals or weights are disclosed. — [Google blog, Smarter organization of top stories in Search](https://blog.google/products/search/smarter-organization-top-stories-search/)
- **VENDOR CLAIM, Mar 8 2021.** Full Coverage, launched in Google News in 2018, came to Search with "new technology that is able to detect long-running news stories that span many days". Examples run from the Super Bowl (days) to COVID-19 (weeks to months). The page is organised into top news, explainers and local coverage. No model or ranking signal is named, and no timeline view is described. — [Google blog, Full Coverage in Search](https://blog.google/products/news/get-full-news-story-full-coverage-search/); press coverage says Google credited BERT — [9to5Google](https://9to5google.com/2021/03/08/google-search-full-coverage/)
- **VENDOR CLAIM, help page.** Full Coverage results are not personalised. It is "primarily used for stories that develop over a period of time". The algorithms pick content by "prominence and freshness of the piece of content, and authoritativeness of the source". — [Google News Help, How Google News stories are selected](https://support.google.com/googlenews/answer/9005749?hl=en)
- **DOCUMENTED, patent, filed 2012.** US 8,832,105, "System for incrementally clustering news stories". New articles are clustered into stories as they arrive. Articles younger than an age limit stay open to reassignment, older ones are locked into their clusters, and the whole corpus is periodically re-clustered to find a better grouping. — [US8832105B2](https://patents.google.com/patent/US8832105)
- **DOCUMENTED, patent family, original filing 2003** (Curtiss, Bharat, Schmitt). US 7,568,148 and its continuations US 8,225,190, US 9,361,369 and US 10,095,752 cover "clustering news online content based on content freshness and quality of content source". — [US7568148B1](https://patents.google.com/patent/US7568148); [US8225190B1](https://www.google.com.au/patents/US8225190)
- **DOCUMENTED, patent family.** US 9,760,636 continues US 8,548,975 and US 9,141,703 ("browsing historical content"). Its background says recent articles ("e.g., news articles from the past 3 days") are grouped into clusters, each representing a single "news story". The goal is to plot one or more stories over time on a graphical display where the user can select articles or clusters, which is an early "story timeline" design. — [US9760636B1](https://patents.google.com/patent/US9760636)
- **OLDER, 2008.** The Google News blog post on keeping stories together is the earliest official mention of the clustering being algorithmic. — [Google News blog 2008](https://news.googleblog.com/2008/05/keeping-good-news-stories-together-just.html)

### Inferences
- The public hints fit a two-level design: short-window event clusters (the patent's "past 3 days") linked into long-running stories ("days … months"), with entity understanding as the glue. This is inferred. Google has not confirmed it as the current production architecture.
- The ranking signals Google names are prominence, freshness, source authority and source diversity. Volume is implicit in "prominence".
- Patents show what Google claimed, not what runs today. The BERT statements (2019/2021) are the only post-2018 model detail.

### Gaps
- No Google engineering blog, talk or paper from 2019-2026 describes Full Coverage's clustering, its thresholds, how it stops a story from drifting, or how entity/topic pages are built. I found none.
- I did not verify the claims text of the patents. The summaries above come from the patent pages' abstracts and backgrounds as shown in search.
- Google News Indonesia: no locale-specific documentation found.

## Q2. Product by product: what is publicly known

### Takeaway
Developer APIs (NewsCatcher, Perigon) and research systems (Event Registry, GDELT papers) document real mechanisms. Consumer apps (Kagi News, Particle, Ground News, Artifact, Dataminr, Bloomberg) publish outputs and claims but no clustering method. Of the products checked, NewsCatcher documents its algorithm most concretely (embedding cosine, then a threshold graph, then Leiden). The most detailed classic design is Event Registry 2014 (online centroid clustering with entities weighted up, periodic merge/split, a k-day expiry, and a supervised cross-lingual cluster merge).

### Cited Findings

**Kagi News (launched Sep 30 2025). VENDOR CLAIM plus a partly open repo**
- It reads "thousands of community curated RSS feeds" and does not scrape. Some feeds carry full text, some only titles or summaries. AI condenses this into one daily briefing with cited sources, published "once per day around noon UTC" and meant to be read in "just five minutes". Stories are generated in the source language and translated with Kagi Translate. The blog post names no model and gives no clustering method. — [Kagi blog, Introducing Kagi News](https://blog.kagi.com/kagi-news)
- The public repo `kagisearch/kite-public` holds the SvelteKit front end, the feed lists, media metadata and content filters, not the backend clustering code. The README says stories are "summarized by advanced language models" and "We require at least 25 feeds for a category in order to surface it in Kagi News". The data (`kite.json`) is CC BY-NC and the code is MIT. — [GitHub kagisearch/kite-public](https://github.com/kagisearch/kite-public)
- A third-party mirror (mintlify.wiki, not Kagi's own docs) describes a server-side pipeline from RSS to "Article Clustering" to AI summaries to a daily snapshot. I could not read the clustering step itself (the page returned 404 on fetch). Treat it as unverified. — [mintlify.wiki mirror](https://mintlify.wiki/kagisearch/kite-public/introduction)
- PRESS: Nieman Lab coverage of the launch. — [Nieman Lab, Oct 2025](https://www.niemanlab.org/2025/10/kagi-news-is-an-ai-powered-app-for-keeping-up-with-the-world/)

**Particle (2024-2026). PRESS only**
- It reportedly uses OpenAI GPT-4o and GPT-4o mini, plus Anthropic and Cohere models and non-LLM Google AI. — [TechCrunch, Nov 2024](https://techcrunch.com/2024/11/12/particle-launches-an-ai-news-app-to-help-publishers-instead-of-just-stealing-their-work)
- The co-founder says podcast segments are matched to news stories with **embedding models, not generative ones**. This is the only stated mechanism. — [TechCrunch, Feb 2026](https://techcrunch.com/2026/02/23/particles-ai-news-app-listens-to-podcasts-for-interesting-clips-so-you-you-dont-have-to/)
- The story model is said to reduce duplication, so readers do not see near-identical stories. — [TechCrunch, Jun 2024](https://techcrunch.com/2024/06/11/ai-news-reader-particle-adds-publishing-partners-and-10-9m-in-new-funding)
- Particle's help article "How does Particle use AI" exists. I did not fetch it. — [Particle help](https://intercom.help/particlenews/en/articles/10113733-how-does-particle-use-ai)

**Ground News. VENDOR CLAIM**
- It says it processes "over 30,000 news events a day" and merges articles about one event into one story page. The matching method is not described. — [Ground News Blindspot page](https://about.ground.news/blindspot)
- Blindspot is decided per story from the bias of the **sources** in the cluster, using source ratings from AllSides, Ad Fontes and MBFC, not article-level bias. The weekly report uses the mean and standard deviation of aggregate bias over the day's top 100 stories (most covered and most read). Ground News pages give two slightly different numeric rules for a blindspot (for example "fewer than 10 Left-leaning sources", or right coverage ≥33% with low-factuality coverage ≤35%), and they do not reconcile. — [Ground News rating system](https://ground.news/rating-system); [about bias ratings](https://ground.news/about-bias-ratings); [Blindspotter methodology](https://ground.news/blindspotter/methodology)

**Artifact (Systrom/Krieger, Jan 2023 to Jan 2024 shutdown). PRESS, older**
- Ranking was transformer-based, used dwell time, read time, shares and DM shares (not clicks alone), and reserved an epsilon-greedy "explore" budget of about 10-20%. Publishers were curated up front. Opening a headline showed coverage across sources. The article gives no clustering or dedup mechanism. — [TechCrunch, Mar 2023](https://techcrunch.com/2023/03/07/the-tech-behind-artifact-the-newly-launched-news-aggregator-from-instagrams-co-founders)
- It shut down in January 2024 for low interest. — [Wikipedia, Artifact (app)](https://en.wikipedia.org/wiki/Artifact_(app))

**NewsCatcher (clustering API). DOCUMENTED**
- Method: cosine similarity between article embeddings, then pairs above `clustering_threshold` become edges of a similarity graph, then the **Leiden** community-detection algorithm finds clusters. The threshold defaults to 0.7, on a 0-1 scale. "Higher values produce smaller, more tightly related clusters." For post-2026 data the "cluster on" variable is ignored and clustering always uses title + content. — [NewsCatcher docs, Clustering news articles](https://www.newscatcherapi.com/docs/news-api/guides-and-concepts/clustering-news-articles)
- The older v2 docs say clustering runs **one page of results at a time**, so it is query-time batch clustering, not a persistent story store. Those docs describe the threshold's effect on cluster count in the opposite direction from the current docs. — [older NewsCatcher docs](https://docs.newscatcherapi.com/api-docs/endpoints-1/search-news/clustering-news-articles)
- Deduplication is a separate step: pairs with embedding cosine above 0.95 are flagged as duplicates. — [NewsCatcher docs, Articles deduplication](https://www.newscatcherapi.com/docs/news-api/guides-and-concepts/articles-deduplication)

**Perigon (Stories API). DOCUMENTED (data model) plus VENDOR CLAIM (method)**
- "Stories group Articles that describe the same ongoing event or theme". Each article belongs to exactly one story. A story has an auto-generated name, summary and description that "evolve as the cluster … grows", automatically tracked changes, and aggregated top People, Companies, Topics, Countries and Locations. — [Perigon docs, Story data](https://perigon.io/docs/story-data)
- Live stories are marked as duplicates of another story when they appear to be about the same event, i.e. a late merge of clusters. — [Perigon docs, Stories overview / story data](https://docs.perigon.io/docs/stories-overview)
- A `minSourceDiversity` filter (0-1) on `/v1/stories` drops single-outlet stories. — [Perigon docs, deduplication](https://perigon.io/docs/api/deduplication)
- VENDOR CLAIM (Perigon staff on DEV.to): clustering "uses semantic similarity, entities, timing, and source signals". Stories carry a generated name, summary, key points and sentiment, and companies carry stock tickers. Unique and reprint counts are separate (e.g. "11 original reports and 28 reprints"). It claims 220,000+ sources. Velocity, history and stats endpoints exist (`/v1/stories/stats/velocity`, `/v1/stories/history`). No algorithm, window or formula is given. — [DEV.to, Perigon News Stories API](https://dev.to/alexperigon/news-stories-api-how-news-clustering-groups-related-articles-into-trackable-narratives-a5e); [DEV.to, story velocity](https://dev.to/alexperigon/breaking-news-api-story-velocity-history-trends-2g2b)

**Event Registry / NewsAPI.ai (Jožef Stefan Institute). DOCUMENTED, older (2014-2016)**
- Ingest was about 75,000 sources and 100k-200k articles a day (2014). NER with disambiguation, plus regex date-mention extraction. — [Leban et al., WWW 2014 companion](https://archives.iw3c2.org/www2014/proceedings/companion/p107.pdf)
- **Event construction:** an "online clustering algorithm", one instance per language. Each article is a vector-space representation of title + body + named entities, with "entities … assigned much higher weights than ordinary words". Each new article goes into the closest cluster. "After every n added articles we reevaluate the clusters and check if some clusters need to be merged or split". Splits use the Bayesian information criterion, and merges use cosine similarity plus Lughofer's ellipsoid criterion. "Since articles on the same event are typically reported only for a few days, we delete the clusters (only from clustering …) that contain articles that are more than k days old." — [Leban et al. 2014](https://archives.iw3c2.org/www2014/proceedings/companion/p107.pdf)
- **Cross-lingual merge:** an SVM trained on expert-labelled cluster pairs decides whether two clusters are one event. Its features are cross-lingual article similarity (LSI plus generalised CCA basis vectors), overlap of the most frequent entities (entities have language-independent IDs), time difference, time variability inside clusters and cluster quality. — [Leban et al. 2014](https://archives.iw3c2.org/www2014/proceedings/companion/p107.pdf); method paper: [Rupnik et al., "News Across Languages", JAIR 2016 / arXiv 1512.07046](https://arxiv.org/abs/1512.07046)
- **Event label and date:** the title and snippet come from the **medoid article** (closest to the cluster centre), using its title and first paragraph. The event date is the most frequent date mention if it is frequent enough, otherwise the **average** article date, "instead of the earliest article date to compensate for clustering errors". — [Leban et al. 2014](https://archives.iw3c2.org/www2014/proceedings/companion/p107.pdf)
- A later paper on real-time cross-lingual event detection and filtering reports more than 100,000 sources in over 10 languages. — [Leban & Fortuna, CEUR-WS Vol-1568](https://meilu.jpshuntong.com/url-687474703a2f2f636575722d77732e6f7267/Vol-1568/paper6.pdf)

**GDELT. DOCUMENTED (third-party academic use; no GDELT clustering product found)**
- Academic work from 2024 builds event detection on GDELT with LLM keyword extraction plus text embeddings, then clustering. It proposes a Cluster Stability Assessment Index. "LLM embeddings combined with clustering" gave the most robust results. — [Tarekegn et al., arXiv 2406.10552](https://arxiv.org/abs/2406.10552)
- Article embeddings built from GDELT themes, entities and tagged events (SIF plus Siamese nets) were tested on about 850k articles and 1M events. — [arXiv 2405.13071](https://arxiv.org/html/2405.13071v1)
- Related, not GDELT: hierarchical, level-wise multilingual news clustering with Matryoshka embeddings (2025). Different embedding prefixes give the event, story and theme levels. — [arXiv 2506.00277](https://arxiv.org/pdf/2506.00277)

**Bloomberg. DOCUMENTED (older paper) plus VENDOR CLAIM**
- "Key News Themes" (arXiv 2006.01117, 2020): semantic clustering plus summarisation turns a user query into a short digest of themes. I read only the abstract snippet. — [arXiv 2006.01117](https://arxiv.org/abs/2006.01117)
- A Bloomberg Professional blog groups headlines sharing a topic code to track an event, treats headline count in a cluster as a significance signal, dedups, then prompts an LLM to extract features (e.g. "could this affect oil supply"). — [Bloomberg Professional blog](https://www.bloomberg.com/professional/blog/using-bloomberg-automated-news-stories-to-predict-market-events)
- VENDOR CLAIM: AI summaries of company news on the Terminal. — [Bloomberg press](https://www.bloomberg.com/company/press/investors-harness-bloombergs-expanded-ai-tools-to-discover-and-summarize-news)

**Dataminr (ReGenAI, Apr 2024). VENDOR CLAIM**
- It "automatically regenerates" event briefs as events unfold, so the label and summary are rewritten on each update rather than written once. It runs on proprietary in-house LLMs trained on a 12+ year event archive, over 1M+ multimodal sources. By Sep 2024 it produced 10x more briefs, including hyperlocal ones. Dataminr claims analysis time fell from more than 30 minutes to under 90 seconds. Event detection and clustering are not described beyond "multi-modal fusion AI". — [Dataminr press, Apr 2024](https://dataminr.com/press/dataminr-unveils-regenai-the-first-generative-ai-that-automatically-regenerates-in-real-time); [Dataminr press, Sep 2024](https://www.dataminr.com/press/announcement/dataminrs-regenai-expands-to-cover-hyperlocal-events-across-the-globe-delivering-10x-more-dynamically-updating-event-briefs); [SiliconANGLE](https://siliconangle.com/2024/04/18/dataminr-launches-regenai-enhance-real-time-event-analysis-generative-ai/)

**AWS reference architecture (not a product).** "Near Real-time News Clustering and Summarization for FSI" uses DBSCAN-style clustering plus LLM summaries. The fetch returned only navigation, so its details are not verified. — [AWS for Industries blog](https://aws.amazon.com/blogs/industries/near-real-time-news-clustering-and-summarization-for-fsi)

### Inferences
- The documented systems split into two families:
  - (a) **Persistent, incremental story stores**: Google patents, Event Registry, Perigon, Dataminr. New article → nearest cluster → periodic merge/split → expiry after a few days for event clusters, plus a separate long-running story or label layer.
  - (b) **Query-time batch clustering**: NewsCatcher. It clusters whatever result set you fetched with a threshold graph and Leiden.

  An entity "key moments" timeline is a query-time problem: the entity's articles over time. Family (b) therefore maps onto it directly, while family (a) supplies the event units that a timeline would select from.
- Entity signals are an explicit clustering feature in every documented case: Event Registry gives entities "much higher weights", Perigon names "entities", and Google talks of "people, places and things". No public system relies on raw text embeddings alone.
- Syndication and reprints are handled as a separate dimension, not by clustering alone: NewsCatcher's dedup at cosine 0.95, Perigon's unique and reprint counts and `minSourceDiversity`, Ground News's source counts.

### Gaps
- No public pipeline found for **Semafor Signals, Perplexity Discover, Apple News, Yahoo News, SmartNews, AlphaSense, Reuters/Thomson Reuters, Wikipedia Current Events/Wikinews/Wikidata timelines** in this pass. These were not researched for lack of budget, so this is not evidence that nothing exists.
- **Indonesian products** (Kurio, BaBe, kumparan, Google News ID): not searched. No findings.
- Kagi's backend clustering code and model choice: not public as far as I could verify. The only pipeline description is a third-party mirror I could not open.
- Perigon's actual algorithm, its time windows, and how often story names are regenerated are not documented.
- Ground News matching: undocumented.

## Q3. Method dimensions across products (embeddings vs lexical, algorithm, LLM role, incremental vs batch, windows, syndication, prominent entities, drift, ranking)

### Takeaway
Where anything is documented, the pre-LLM generation (Google News of the 2000s-2010s, Event Registry) used lexical/TF-IDF vectors with entity boosting, online nearest-centroid assignment, periodic merge/split and a few-day expiry. The 2024-2026 generation (NewsCatcher, Perigon, Particle, GDELT research) uses dense embeddings with a cosine threshold or graph community detection. LLMs are used for **labels, summaries and key points that regenerate as the cluster grows**, not, in anything documented, for the merge decision itself. No product documents how it handles very prominent entities or story drift, beyond merge/split and expiry.

### Cited Findings
- **Representation.** Lexical vectors (title + body + entities, entities weighted up) in Event Registry 2014 — [Leban et al.](https://archives.iw3c2.org/www2014/proceedings/companion/p107.pdf). Dense embeddings in NewsCatcher — [NewsCatcher docs](https://www.newscatcherapi.com/docs/news-api/guides-and-concepts/clustering-news-articles) — and in Particle's podcast matching — [TechCrunch 2026](https://techcrunch.com/2026/02/23/particles-ai-news-app-listens-to-podcasts-for-interesting-clips-so-you-you-dont-have-to/). BERT for story boundaries at Google (claim) — [Google 2019](https://blog.google/products/search/smarter-organization-top-stories-search/).
- **Algorithm.** Online nearest-cluster with BIC split and cosine/ellipsoid merge every n articles (Event Registry) — [Leban et al.](https://archives.iw3c2.org/www2014/proceedings/companion/p107.pdf). Threshold similarity graph plus Leiden (NewsCatcher) — [NewsCatcher docs](https://www.newscatcherapi.com/docs/news-api/guides-and-concepts/clustering-news-articles). Incremental with an age-locked freeze plus periodic full re-cluster (Google patent) — [US8832105](https://patents.google.com/patent/US8832105).
- **Cluster merging across languages or late duplicates.** A supervised classifier (SVM) on cluster-pair features (Event Registry) — [Leban et al.](https://archives.iw3c2.org/www2014/proceedings/companion/p107.pdf). Perigon marks a live story as a duplicate of another, mechanism unstated — [Perigon docs](https://docs.perigon.io/docs/stories-overview).
- **Time windows.** "Past 3 days" for a news cluster in the Google patent background — [US9760636](https://patents.google.com/patent/US9760636). Clusters with articles older than k days are deleted from active clustering in Event Registry — [Leban et al.](https://archives.iw3c2.org/www2014/proceedings/companion/p107.pdf). Long-running stories of "many days" up to months at Google (claim) — [Google 2021](https://blog.google/products/news/get-full-news-story-full-coverage-search/).
- **Labels.** Medoid article title + first paragraph in Event Registry (pre-LLM) — [Leban et al.](https://archives.iw3c2.org/www2014/proceedings/companion/p107.pdf). LLM-generated name, summary and key points that evolve as the cluster grows at Perigon — [Perigon story data](https://perigon.io/docs/story-data). Briefs regenerated as events unfold at Dataminr — [Dataminr](https://dataminr.com/press/dataminr-unveils-regenai-the-first-generative-ai-that-automatically-regenerates-in-real-time). Daily LLM summaries with citations at Kagi — [Kagi blog](https://blog.kagi.com/kagi-news).
- **Event date.** The most frequent in-text date, otherwise the average article date, not the earliest, to be robust to mis-clustered old articles (Event Registry) — [Leban et al.](https://archives.iw3c2.org/www2014/proceedings/companion/p107.pdf).
- **Syndication.** Dedup at cosine >0.95 (NewsCatcher) — [NewsCatcher dedup](https://www.newscatcherapi.com/docs/news-api/guides-and-concepts/articles-deduplication). Unique vs reprint counts and `minSourceDiversity` (Perigon) — [Perigon dedup](https://perigon.io/docs/api/deduplication); [DEV.to](https://dev.to/alexperigon/news-stories-api-how-news-clustering-groups-related-articles-into-trackable-narratives-a5e).
- **Ranking.**
  - Google (claim): prominence, freshness, source authority, diversity — [Google help](https://support.google.com/googlenews/answer/9005749?hl=en); freshness and source quality inside clustering — [US7568148](https://patents.google.com/patent/US7568148).
  - Bloomberg: headline count as significance — [Bloomberg blog](https://www.bloomberg.com/professional/blog/using-bloomberg-automated-news-stories-to-predict-market-events).
  - Perigon: velocity and source diversity — [DEV.to velocity](https://dev.to/alexperigon/breaking-news-api-story-velocity-history-trends-2g2b).
  - Ground News: most covered plus most read — [Ground News](https://about.ground.news/blindspot).
  - Artifact: engagement such as dwell and shares — [TechCrunch 2023](https://techcrunch.com/2023/03/07/the-tech-behind-artifact-the-newly-launched-news-aggregator-from-instagrams-co-founders).
- **Multi-level (event, story, theme).** Different Matryoshka embedding prefixes give the levels (research, 2025) — [arXiv 2506.00277](https://arxiv.org/pdf/2506.00277). Google's days-to-months long-running stories imply a level above event clusters — [Google 2021](https://blog.google/products/news/get-full-news-story-full-coverage-search/).

### Inferences
- The recurring recipe for "story drift" is structural, not a single threshold: a short-lived event layer (expires in days) plus a story layer that links events, plus periodic merge/split. Event Registry's "delete after k days" plus a cross-cluster merge model, and Google's age-locked incremental clustering, are both forms of it.
- **Very prominent entities.** No source says how a product stops "everything about the president" becoming one cluster. Event Registry's strong entity weighting would make that worse, which suggests the time window and the per-event expiry are what break such clusters apart. This is inference, not documented.
- A finding that is directly reusable: label an event by its medoid, and date it by the dominant mentioned date or the average date, not the earliest article. That is cheap and robust.

### Gaps
- No product documents how it handles a hyper-prominent entity, how it splits a drifting story, or what its time windows are, except Event Registry's unspecified "k days" and the patent's "3 days" example.
- I found no documented case of an LLM making cluster **merge** decisions in production. Research papers do this, and other notes should cover them.

## Q4. Published cost and latency numbers

### Takeaway
Almost none exist. The only figures found are vendor throughput or volume claims and one time-saving claim from Dataminr. No product publishes the cost per story of its LLM summaries, or the latency of clustering.

### Cited Findings
- Event Registry (2014): 100k-200k articles a day from about 75k sources — [Leban et al.](https://archives.iw3c2.org/www2014/proceedings/companion/p107.pdf).
- Ground News: "over 30,000 news events a day" (claim) — [Ground News](https://about.ground.news/blindspot).
- Perigon: 220,000+ sources (claim) — [DEV.to](https://dev.to/alexperigon/news-stories-api-how-news-clustering-groups-related-articles-into-trackable-narratives-a5e).
- Kagi: one batch a day at about 12:00 UTC, a 5-minute read, at least 25 feeds per category — [Kagi blog](https://blog.kagi.com/kagi-news); [kite-public README](https://github.com/kagisearch/kite-public).
- Dataminr: event analysis time from more than 30 minutes to under 90 seconds; 10x more briefs by Sep 2024 (claim) — [Dataminr Sep 2024](https://www.dataminr.com/press/announcement/dataminrs-regenai-expands-to-cover-hyperlocal-events-across-the-globe-delivering-10x-more-dynamically-updating-event-briefs).
- Particle: model mix includes GPT-4o mini, i.e. small cheap models (press) — [TechCrunch 2024](https://techcrunch.com/2024/11/12/particle-launches-an-ai-news-app-to-help-publishers-instead-of-just-stealing-their-work).

### Inferences
- Kagi's once-a-day batch is a documented production precedent showing that a daily batch (no streaming) is acceptable for a summarised-story product. That is directly relevant to a single-user, about 90k articles/month aggregator.

### Gaps
- No cost per article or per story, no tokens per summary, and no clustering latency was found for any product.

## Q5. Common patterns, and what is new in the LLM era

### Takeaway
Common across eras: an entity-aware similarity, a short event window with expiry, incremental assignment with periodic merge/split, separate handling of syndication or reprints, and ranking by coverage volume, source diversity and freshness. New in 2024-2026: dense multilingual embeddings replacing TF-IDF/LSI (which makes cross-lingual linking almost free), graph community detection (Leiden) over threshold graphs, and LLM-written **story names, summaries and key points that are regenerated as the cluster grows**. Labelling used to be "the medoid's headline". Clustering itself is still classical in every documented product.

### Cited Findings
- Pre-LLM labels were the medoid title and first paragraph — [Leban et al. 2014](https://archives.iw3c2.org/www2014/proceedings/companion/p107.pdf). LLM-era labels are an auto-generated name, summary and description that "evolve as the cluster grows" — [Perigon](https://perigon.io/docs/story-data) — and briefs that "regenerate in real time" — [Dataminr](https://dataminr.com/press/dataminr-unveils-regenai-the-first-generative-ai-that-automatically-regenerates-in-real-time).
- Dense embeddings with graph clustering: [NewsCatcher](https://www.newscatcherapi.com/docs/news-api/guides-and-concepts/clustering-news-articles). LLM embeddings plus clustering judged most robust on GDELT — [arXiv 2406.10552](https://arxiv.org/abs/2406.10552).
- Cross-lingual linking used to need a trained SVM over LSI/CCA similarity — [Leban et al. 2014](https://archives.iw3c2.org/www2014/proceedings/companion/p107.pdf); [Rupnik et al. JAIR](https://arxiv.org/abs/1512.07046). Multilingual embeddings now make one-level and multi-level clustering across languages direct — [arXiv 2506.00277](https://arxiv.org/pdf/2506.00277).
- Source-diversity framing as a product feature (Ground News blindspot, Perigon `minSourceDiversity`, Google "diverse sources") — [Ground News](https://ground.news/rating-system); [Perigon](https://perigon.io/docs/api/deduplication); [Google 2019](https://blog.google/products/search/smarter-organization-top-stories-search/).
- Daily batch LLM briefings with citations (Kagi) — [Kagi blog](https://blog.kagi.com/kagi-news).

### Inferences
- For a per-entity "key moments" timeline, the market pattern that holds up is:
  1. Short-window event clusters from embeddings, with entity overlap as an extra feature, a cosine threshold or graph community detection, and dedup of reprints first.
  2. Entity-filtered selection of those events over time.
  3. One LLM label per event, regenerated only when the event grows.
  4. Rank by distinct-source count and volume, with the medoid and average-date heuristics for anchoring.

  This is a synthesis, not something any one product documents end to end.
- No product found publicly offers an "entity page timeline of key moments" with a documented method. Perigon (stories with top people and companies) and Event Registry (events searchable by entity) come closest as data models. Google's patent on plotting stories over time is the closest UI precedent.

### Gaps
- Nothing public shows whether any product uses an LLM to decide merges or splits in production, or uses LLM-judged "significance" to pick key moments.
- Wikipedia Current Events / Wikidata timelines, a possible human-curated benchmark for "key moments", were not researched here.

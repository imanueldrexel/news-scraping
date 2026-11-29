# Alternative units for an entity's news timeline, and how products and research define and display "key moments"

Scope note. These are web-research notes from 2026-11-29. Primary sources were read in full where possible: the Ghalandari & Ifrim 2020 and Hu et al. 2024 PDFs were text-extracted, and the Story Forest paper was read via ar5iv. Product behaviour is labelled in three ways:
- **[documented]**: the vendor's own docs or help pages.
- **[vendor claim]**: marketing or blog assertions.
- **[third-party]**: mirrors, press, or community docs.

In-house context (from the assignment, not researched): the current unit is a "moment". It is a cluster of an entity's central articles, built from embedded atoms plus an LLM pair judge. It scores 83–87/100 judged pure against a bar of 96/100.

---

## 1. Timeline-summarization (TLS) units: what is one timeline item, and how is it evaluated?

### Takeaway
In academic TLS, a timeline item is **a date plus a short summary of that date**. It is scored by ROUGE against a reference timeline (often with date alignment) and by Date-F1. No standard TLS benchmark measures purity, meaning whether one item mixes two occurrences. The event-clustering variants (CLUST, LLM-TLS, SUnSET) all add a hard temporal constraint to keep items apart:
- CLUST: edges only between articles ≤1 day apart, and one event per date.
- LLM-TLS: candidate pairs must share the same event date.

CLUST was observed to merge separate events on close dates. That is exactly the failure seen in-house.

### Cited Findings
- **Three approach types for full TLS** (Ghalandari & Ifrim 2020) — [ACL 2020](https://aclanthology.org/2020.acl-main.122.pdf):
  - **Direct summarization**: extract the timeline from all sentences at once. This is Martschat & Markert 2018's combinatorial optimisation, state of the art but "does not scale well".
  - **Date-wise**: select l dates, then summarise each date in about k sentences.
  - **Event detection**: cluster articles into events, rank them, then summarise each.
- **The date-wise unit is literally a date.** Candidate dates are (i) article publication dates and (ii) dates mentioned in the text, resolved with HeidelTime. Date ranking compares PUBCOUNT, MENTIONCOUNT and a SUPERVISED regressor. Each date's summary draws on sentences published on or just after the date (P_d) or sentences that mention it (M_d) — [ACL 2020](https://aclanthology.org/2020.acl-main.122.pdf).
- **The authors argue for events over dates as the unit**, because "multiple events can happen on the same day, and an event can potentially span multiple days" — [ACL 2020](https://aclanthology.org/2020.acl-main.122.pdf).
- **CLUST method** — [ACL 2020](https://aclanthology.org/2020.acl-main.122.pdf):
  - Articles are TF-IDF unigram vectors. Markov Clustering runs on a graph with an edge between two articles only if their publication dates are ≤1 day apart, weighted by cosine similarity. This "ensures that clusters do not have temporal gaps".
  - A cluster's date is the date most often mentioned inside it. Clusters are ranked by DATEMENTIONCOUNT, which beat SIZE and the supervised regressors, and summarised with CENTROID-OPT.
  - Clusters whose date is already used are skipped: "we can only recognize one event per day".
- **CLUST's observed failure**: "CLUST often merges articles from close dates together that would belong to separate events on ground-truth timelines, which may suggest that a different granularity of clusters is required depending on the task." CLUST did worse than DATEWISE everywhere, and beat Martschat 2018 only on ENTITIES — [ACL 2020](https://aclanthology.org/2020.acl-main.122.pdf).
- **The ENTITIES dataset is entity-centric** — [ACL 2020](https://aclanthology.org/2020.acl-main.122.pdf):
  - Size: 47 topics and timelines, mostly people.
  - Ground truth: CNN Fast Facts, the full "people" category plus a few others.
  - Input: Guardian API articles matched on the entity's surname (last token) for people.
  - Span and density: about 4,437 days (~12 years) on average, 959 articles and 600 publication dates per task. The average timeline has l=23 dates and k=1.2 sentences per date (a date compression ratio of 0.06).
  - Coverage: only 51% of ground-truth dates are publication dates in the collection, and 65% are mentioned dates.
  - It is the hardest dataset: Date-F1 is about 0.20 for DATEWISE and 0.174 for CLUST, against 0.757 for the Date Oracle.
- **Redundancy, measured as the share of adjacent-date pairs one day apart**: 0.03 for ENTITIES ground truth, against 0.18 for Martschat, 0.30 for DATEWISE and 0.05 for CLUST. In other words, automatic systems over-select days next to each other that "often tend to refer to the same event". The authors warn that "high redundancy is a safer strategy for optimizing TLS metrics", and recommend qualitative analysis and user studies — [ACL 2020](https://aclanthology.org/2020.acl-main.122.pdf).
- **Title-only summaries** (DATEWISE built from headlines) raise alignment-ROUGE precision at the cost of recall, and leave AR-F unchanged on ENTITIES — [ACL 2020](https://aclanthology.org/2020.acl-main.122.pdf).
- **LLM-TLS (Hu, Moon & Ng, ACL 2024)** — [ACL 2024](https://aclanthology.org/2024.acl-long.390.pdf):
  - **Atom**: each incoming article is summarised by an LLM into "the most pivotal event linked to the topic keywords", in the format "YYYY-MM-DD: description". So it is one dated event atom per article.
  - **Linking**: the atom is embedded with GTE, and the top N similar atoms are retrieved (N=10/20/50 barely changes results). A few-shot LLM pseudo-oracle (Llama2-13B) answers "do events i and j refer to the same event?". A yes adds an edge.
  - **Constraint**: "a date heuristic that filters candidates to ensure they share the same date with the query event".
  - **Unit**: "a cluster represents an individual event" (a connected component). Clusters are ranked by node count, and TextRank picks the top-k descriptions, which are concatenated as the item summary.
  - **ENTITIES results**: LLM-TLS-hybrid AR-1 0.099, AR-2 0.043, Date-F1 0.254, against DATEWISE 0.057, 0.017, 0.205 and CLUST 0.051, 0.015, 0.174.
  - **Value of the LLM atom**: ablation on ENTITIES shows LLM atoms beat headline atoms (Date-F1 0.242 vs 0.142) and first-sentence atoms (0.134).
- **LLM-TLS clustering quality on sampled noisy CrisisLTLSum timelines**: Llama2-13B pair-oracle clustering F1 87.26 (sd 4.95), against GPT-4 asked to cluster everything at once at F1 56.65 (sd 16.08). Note this is pairwise-clustering F1, not a strict purity count — [ACL 2024](https://aclanthology.org/2024.acl-long.390.pdf).
- **LLM-TLS costs and accuracy**: 4.8% of 1,000 Llama2-13B event summaries on ENTITIES were factually inconsistent (GPT-4 check plus manual verification). Compute was 18 h of A100 for ENTITIES topic TLS and 36 h 20 min for the hybrid input — [ACL 2024](https://aclanthology.org/2024.acl-long.390.pdf).
- **SUnSET (Sim et al., arXiv 2507.21903, 2025)** — [arXiv](https://arxiv.org/html/2507.21903v3):
  - **Atom**: the LLM (Qwen2.5-72B) extracts *multiple* events per article, each with a date and up to 5 stakeholders (persons or organisations), normalised against Wikidata. These are Stakeholder-Event-Time triplets.
  - **Linking**: events are embedded with GTE-ModernBERT, linked to their top-20 neighbours by cosine plus shared-stakeholder relevance, with an optional rule requiring a minimum number of shared stakeholders. The authors deliberately avoid pairwise LLM re-clustering as too costly.
  - **Results**: Crisis Date-F1 0.389 vs 0.329 for LLM-TLS; T17 0.576.
  - **Granularity claim**: extracting several events per article is the main claimed gain.
  - **What is missing**: merge/split errors are not quantified and cluster quality has no human evaluation. β was swept on the benchmark itself.
- **CrisisLTLSum (2022)**: 1,000 local-crisis timelines (wildfires, local fires, traffic, storms) built from tweets. It was the first benchmark for abstractive timeline summarization in the crisis domain or on Twitter — [arXiv 2210.14190](https://arxiv.org/pdf/2210.14190).

### Inferences
- The field's metrics (alignment-ROUGE, Date-F1) reward getting the right *dates* with on-topic words. They would not penalise an item that blends two same-day occurrences, so published TLS numbers say nothing about the 96/100 purity bar. Purity has to be measured in-house; the OPS-53 judge panel already does this.
- Two research groups independently landed on a **date as a hard partition key**: CLUST (one event per day, ≤1-day edges) and LLM-TLS (same-date candidates only). That is the cheapest structural purity device the literature offers. It removes cross-day follow-ups, reactions and changed decisions from any one item, but it does not separate two occurrences on the same day (two speakers, conflicting counts).
- LLM-TLS's unit, a connected component of yes-edges, can chain A~B~C into one item even when A≁C. If the in-house moment uses components or average linkage, this is a likely source of mixing. Complete-linkage or clique membership (every pair judged same) is the stricter variant; it is not used in the papers.
- SUnSET's per-article multi-event atoms with named stakeholders map onto the in-house failure "different speakers on one theme merged". A stakeholder-must-match rule is a cheap partition key alongside date.

### Gaps
- Martschat & Markert 2018 was not read directly; its description here comes from Ghalandari & Ifrim.
- No 2025–2026 TLS paper found reports a **purity or homogeneity** metric for timeline items.
- No paper found evaluates "never merge two occurrences" as a hard constraint.
- LLM-TLS's exact pair prompt (Appendix A.2.2) was not extracted.

---

## 2. Story/thread units with sub-events: how is "one occurrence" defined?

### Takeaway
Systems that ship stories separate **two levels**:
- a fine "event" that is close to near-duplicate ("documents that contain highly similar information");
- a coarser story or thread that links events by temporal or causal edges.

The fine event is where purity is claimed: Story Forest reports event-cluster homogeneity of 0.960. Follow-ups and reactions live as *separate linked nodes*, not as members of one event. Wikipedia's Current Events Portal does the same by hand, with one short dated entry per development under a subheader that links to the larger event.

### Cited Findings
- **Story Forest definitions** (Liu et al., CIKM 2017 / TKDD 2020, Tencent) — [arXiv/ar5iv](https://ar5iv.labs.arxiv.org/html/1803.00189); [TKDD 2020 PDF](https://sites.ualberta.ca/~dniu/Homepage/Publications_files/bliu-TKDD20.pdf):
  - Event: "a set of one or several documents that contain highly similar information", the smallest unit.
  - Story: "a tree of events that revolve around a group of specific persons and happen at certain places during specific times". Edges mark temporal or causal links.
  - Topic: a set of correlated stories.
- **EventX, Story Forest's two-layer event extraction** — [ar5iv](https://ar5iv.labs.arxiv.org/html/1803.00189):
  - Layer 1: keyword co-occurrence graph communities, with documents assigned by TF-IDF cosine.
  - Layer 2: inside each community, an **SVM same-event pair classifier** over title, content and first-sentence similarities. Connected documents are then clustered again.
- **Story Forest tree updates are online and never restructure past nodes**, "so users see a consistent view". There are three operations:
  - **merge**: the new event's centroid is judged the same event as an existing node;
  - **extend**: attach as a child by compatibility × coherence × time penalty;
  - **insert**: attach under the root when strength is low.

  Source: [ar5iv](https://ar5iv.labs.arxiv.org/html/1803.00189).
- **Story Forest numbers** — [ar5iv](https://ar5iv.labs.arxiv.org/html/1803.00189):
  - **Event clustering on 3,500 annotated documents**: homogeneity 0.960, completeness 0.965, V-measure 0.962. KeyGraph scored 0.554, 0.989, 0.710.
  - **Purity in a user study**: 84.7% of stories (221 of 261) had both pure story clusters and pure event nodes.
  - **Correct structure edges**: 82.8% for trees, against 58.3% for flat timelines and 32.9% for graphs.
  - **Readability preference**: tree 187, flat 88, thread 84, timeline 52 (out of 221).
  - **Speed**: about 26 s per day of news on a laptop, for about 165k docs/day.
- **Wikipedia Current Events Portal** — [WP: How the Current events page works](https://en.wikipedia.org/wiki/Wikipedia:How_the_Current_events_page_works); [Edit instructions](https://en.wikipedia.org/wiki/Portal:Current_events/Edit_instructions):
  - **Entry form**: an entry is a "brief summary … preferably no more than 30–40 words", a complete sentence in the present tense, filed under the event's local date and a category heading.
  - **Sources**: at least one reliable external source, and stories without links may be removed.
  - **Parts of larger events**: "Part of a larger event goes under a subheader that links to that event."
  - **Exclusions**: editorials and opinion, sensationalism, "non-events", speculation, ordinary deaths, regional or topical-only stories.
  - **Notability is per item**: inclusion of one event does not make similar ones notable ("Aftershocks … need their own consideration").
  - **Not specified**: the page does not explicitly say "one entry per event", nor how follow-ups or reactions are treated.
- **EventKG** — [arXiv 1804.04526](https://arxiv.org/pdf/1804.04526); [arXiv 1905.08794](https://arxiv.org/pdf/1905.08794):
  - EventKG v1.1 merges events from Wikidata, DBpedia, YAGO, WCEP and Wikipedia event lists into over 690k events and 2.3M temporal relations.
  - At analysis time only 33% of Wikidata events had temporal information and 11.7% had spatial information.
  - The 2019 follow-up builds **biographical timelines** ("significant happenings in a person's life") from these relations, for example Obama → "first inauguration of Barack Obama".
- **Real-time story identification (arXiv 2508.08272, 2025)**:
  - Definition: stories are "topical collections" grouped by particular events, places and people rather than general similarity.
  - Method: event and entity extraction combined with online topic models (BERTopic, DBStream, TextClust).
  - Evaluation: one month of Slovene news, judged only qualitatively ("sensible"), with no purity numbers.

  Source: [arXiv](https://arxiv.org/abs/2508.08272).

### Inferences
- Story Forest gets near-96% homogeneity by keeping its *event* unit narrow (highly similar information, a supervised pair classifier) and pushing everything else (follow-ups, reactions, decisions that change) into **tree edges**. This is the closest published precedent for "pure core plus linked follow-ups".
- WCEP-style entries are "one development, one dated line, under a parent story header". Each development, reaction or reversal is its own line, and the only grouping is a subheader. The unit is a *development*, not a *cluster of coverage*.
- Knowledge-graph events (Wikidata, EventKG) are curated, sparse and biased to notable entities. They are not a source for Indonesian mid-tier entities, but they are a model for labels (named event, date, participants).

### Gaps
- No Wikinews guideline on "one occurrence" was found.
- The WCEP talk-page practice on reactions and follow-ups was not read.
- Wikidata P793 ("significant event") usage was not confirmed from a primary page.
- The ENTITIES-style "Timeline of X" Wikipedia guideline was not fetched.

---

## 3. Products: how do they define, label and display story clusters or entity timelines?

### Takeaway
Every product found clusters by **story or event** and shows a story page: a summary, the source count, and sometimes perspectives and a timeline. **None found documents a per-entity "key moments" timeline.** Entity pages (Particle, Perigon filters) are feeds of stories that mention the entity.

Where thresholds are documented, they are low bars:
- Particle: ≥3 articles from ≥2 publishers.
- Event Registry: ≥5 articles.
- NewsCatcher: cosine 0.7 for clustering, but 0.95 for duplicates.

Purity is not claimed anywhere; one product even defines stories as "event *or theme*". Follow-ups are handled as story *evolution*, with the summary updated in place, not as separate items. The exception is Google Full Coverage's timeline, which exists for long-running stories only.

### Cited Findings
- **Google Search Top Stories and Full Coverage**:
  - [documented/vendor] Top stories results are grouped by story using "a new story-understanding technology to map the people, places and things involved in a news story, and then draw connections between them" — [Google blog, Dec 2019](https://blog.google/products/search/smarter-organization-top-stories-search/).
  - [documented] Full Coverage in Search (2021) shows top headlines from different sources, videos, local reports, FAQs, social commentary "and a timeline for stories that have played out over time". It is "designed specifically for long-running stories, rather than one-off events" — [Google blog, 2021](https://blog.google/products/news/get-full-news-story-full-coverage-search/).
  - [third-party] TechCrunch criticised the algorithmic clustering for lumping different stories together (an iPhone ad-data story with an unrelated one) — [TechCrunch](https://techcrunch.com/?p=63919).
  - [third-party] The timeline was announced at I/O 2019 — [SERoundtable](https://www.seroundtable.com/google-top-stories-io-27532.html).
- **Perigon** [documented] — [Perigon docs: Story Data](https://perigon.io/docs/story-data):
  - Definition: "Stories group Articles that describe the same ongoing event or theme".
  - Structure: "1 Story ➝ N Articles (an Article belongs to only one Story)".
  - Content: an auto-generated name, summary and description "that evolve as the cluster … grows". Top people, companies, topics and locations are aggregated, and the story "automatically tracks changes … as it develops".
  - Split and follow-up rules are undocumented.
  - [vendor claim] 181,013 SVB articles were distilled into 126 stories — [Perigon Wire](https://perigon.io/wire/stories-api).
  - [documented, from search snippet] Reprints and near-identical clusters are flagged, with a show/hide option — [Perigon dedup docs](https://perigon.io/docs/api/deduplication).
- **NewsCatcher** [documented] — [NewsCatcher clustering guide](https://www.newscatcherapi.com/docs/news-api/guides-and-concepts/clustering-news-articles); [dedup guide](https://www.newscatcherapi.com/docs/news-api/guides-and-concepts/articles-deduplication):
  - Clustering: `clustering_threshold` is the minimum cosine similarity for two articles to share a cluster, default 0.7. Pairs above it become edges, and Leiden community detection forms the clusters.
  - Deduplication is separate, with a fixed threshold of 0.95.
  - An older v3 page describes the threshold's direction confusingly, so the two versions conflict.
  - Community detection over a threshold graph has the same chaining property as connected components.
- **Event Registry** (academic descriptions, 2014–2016, not current docs):
  - An event is "any significant happening that is being reported about in the media".
  - Articles are clustered online per language and merged across languages.
  - A cluster becomes an event at a minimum size, 5 articles in one description, and gets an ID, date, location and entities.

  Sources: [Rupnik et al. JAIR / arXiv 1512.07046](https://arxiv.org/pdf/1512.07046); [WWW 2014 companion](https://archives.iw3c2.org/www2014/proceedings/companion/p107.pdf).
- **GDELT blog (June 2021), clustering vs entity grouping** — [GDELT blog](https://blog.gdeltproject.org/?p=14006):
  - Embedding or text clustering "can blend distinct storylines" and yields groups that mix unrelated topics.
  - Grouping by shared salient entities is cheaper and "rarely joins completely unrelated stories". But it merges related-but-separate storylines (a politician's domestic agenda vs foreign summits) and lumps all coverage of a lesser-covered entity together.
  - The conclusion: neither approach adequately solves storyline grouping.
- **Particle** [documented] — [Particle help: Stories](https://intercom.help/particlenews/en/articles/10094099-particle-stories):
  - Story threshold: "A Particle Story is generated when at least 3 different articles are published from at least 2 different publishers".
  - Story page: summary styles (bullets, 5 Ws, ELI5), Opposite Sides, a political spectrum, quotes, an article list, supporting excerpts behind each bullet, and related stories.
  - Entities: tappable people, places and things show Wikipedia background, and following one puts "any news around it" in the feed.
  - No per-entity timeline is documented.
- **Kagi News (Kite)**:
  - [documented] Updates once per day at 12:00 UTC, built from public RSS only; summaries are LLM-made from multiple sources. Data is in `kite.kagi.com/kite.json` (CC BY-NC). Clustering is server-side and not open — [GitHub kite-public](https://github.com/kagisearch/kite-public).
  - [third-party mirror] A cluster is "a group of articles from different publishers that all cover the same real-world event". The story object carries `unique_domains` and `number_of_titles`, plus nullable `perspectives: Perspective[]` and `timeline: TimelineEvent[]` — [mintlify mirror](https://mintlify.wiki/kagisearch/kite-public/api/stories).
  - [third-party, conflicting] One source says the timeline is a front-end-only feature missing from RSS — [Coves PRD](https://alpha.tangled.sh/bretton.dev/coves/blob/main/docs/aggregators/PRD_KAGI_NEWS_RSS.md).
  - What follows from this: Kagi's timeline is a *per-story background timeline* generated inside one story, not an entity timeline.
- **Ground News**:
  - [documented] A story page has a "Full Coverage" carousel of all sources on that story — [Ground News help](https://help.ground.news/en/articles/5609857).
  - [vendor blog] A hand-made "Timeline" format exists, for example events following the Canada–India Nijjar dispute — [Ground News](https://ground.news/blog).
  - No documented algorithmic entity timeline.

### Inferences
- The market sets the bar as "same story" with low article thresholds and evolving summaries. Products tolerate theme-level mixing because the item is a *story to read*, not a *dated fact*. A strict "one item = one occurrence" guarantee would go beyond anything documented, so there is no vendor recipe to copy for purity.
- Where timelines appear (Google Full Coverage, Kagi `timeline`, Ground News), they sit *inside a story* and list dated developments. That is the WCEP pattern again: a parent story with a list of dated developments.
- NewsCatcher's two thresholds (0.7 "cluster" vs 0.95 "duplicate") are a documented instance of the two-level split: a strict near-duplicate group beside a loose topical group.

### Gaps
- No documentation was found for:
  - **Apple News**, **Semafor Signals** and **Bloomberg/Reuters entity pages** (not searched within the budget);
  - **Crunchbase news** and **LinkedIn company pages**;
  - Google patents on story clustering beyond [US8832105](https://patents.google.com/patent/US8832105), which appeared in results but was not read.
- Event Registry's current (2023–2026) API definition of an event was not retrieved; the figures above are from 2014–2016 papers.
- GDELT's own event or "story" data model was not researched beyond the blog post.
- No product was found that shows **per-entity key moments**. This is an absence of evidence within about 20 queries, not proof that none exists.

---

## 4. Article-level items with dedup, headline timelines grouped only by syndication, and hybrid two-level displays

### Takeaway
The literature offers three cheaper units.

**One representative article or headline per occurrence-day.**
- Title-only date summaries keep ENTITIES alignment-ROUGE F flat (equal) while raising precision.
- Headline atoms lose to LLM atoms on date selection (Date-F1 0.142 vs 0.242).

**Strict near-duplicate (syndication) groups.**
- NewsCatcher dedup at 0.95.
- Perigon reprint flags.

**Two-level displays: a pure core with linked related or follow-up items.**
- Story Forest trees: 82.8% correct edges, preferred for readability.
- WCEP subheaders.
- Google and Kagi in-story timelines.

### Cited Findings
- Headline-only date summaries: "Using only titles generally increases AR Precision at the cost of Recall. AR-F is negatively affected in CRISIS but does not change in ENTITIES" — [Ghalandari & Ifrim 2020](https://aclanthology.org/2020.acl-main.122.pdf).
- Headline as the event atom on ENTITIES: Date-F1 0.142 vs 0.242 for LLM-summarised atoms, and first sentence 0.134 — [Hu et al. 2024, Table 6](https://aclanthology.org/2024.acl-long.390.pdf).
- Syndication-level grouping is documented:
  - NewsCatcher: duplicates at a fixed 0.95, separate from clustering at 0.7 — [NewsCatcher dedup](https://www.newscatcherapi.com/docs/news-api/guides-and-concepts/articles-deduplication).
  - Perigon: flags reprints and near-identical clusters — [Perigon dedup](https://perigon.io/docs/api/deduplication).
  - GDELT: exact-match detection catches only near-duplicates; its Douyin Pay example has two near-identical headlines and a third, differently worded article on the same announcement — [GDELT blog](https://blog.gdeltproject.org/?p=14006).
- Two-level structure in research: Story Forest events (narrow, homogeneity 0.96) are linked by merge, extend and insert into trees. Users preferred trees over flat timelines (187 vs 52 of 221 stories) — [ar5iv](https://ar5iv.labs.arxiv.org/html/1803.00189).
- Two-level structure in editorial practice: WCEP's "Part of a larger event goes under a subheader that links to that event" — [WP: How the CE page works](https://en.wikipedia.org/wiki/Wikipedia:How_the_Current_events_page_works).
- Two-level structure in products: Google Full Coverage (story page with an internal timeline, long-running stories only) — [Google 2021](https://blog.google/products/news/get-full-news-story-full-coverage-search/). Particle "related stories" on a story page — [Particle help](https://intercom.help/particlenews/en/articles/10094099-particle-stories).

### Inferences
- **Option A: "headline timeline"**, one row per syndication group (same day, near-duplicate text), showing the earliest or most-sourced headline, its date, and the count of reprints and portals.
  - Purity: holds by construction, with one caveat. An item is one news report plus copies of it, so it can only "mix" if a single article covers two occurrences or a near-duplicate threshold misfires.
  - What it gives up: no generated label (the headline is the label), many rows per occurrence (tolerated over-splitting), and less "N articles / M portals" signal, because independent write-ups of the same occurrence stay separate.
  - The ENTITIES numbers suggest headline items are not much worse on reference-alignment metrics.
- **Option B: "pure core plus related"**:
  - The core item is either a syndication group, or a strict clique: same day, every pair judged the same occurrence, ideally the same stakeholder/speaker.
  - Independent coverage, follow-ups and reactions are attached as **links labelled "related" or "follow-up"**, not counted in the item's N/M and not covered by its label.
  - The purity claim applies only to the core. This is what Story Forest and WCEP do structurally.
- **Option C: date as the partition key** (one item per entity-day, as in CLUST and LLM-TLS). The *label* must then cover the day, not "one occurrence", or it mixes two events on the same day. This is only safe if the label is a list ("2 events on 12 Nov: …"), which is a WCEP-style list of developments.

### Gaps
- No user study was found that compares headline timelines with generated-label timelines for entity pages.
- There is no public number for how often one syndication group (≥0.95 similarity) contains two occurrences. That would need an in-house measurement with the OPS-53 panel.
- The Indonesian syndication rate (the same wire copy across portals) is unknown here.

---

## 5. Which units make the purity claim easy to guarantee by construction, and what user value is lost?

### Takeaway
Purity is easiest when merging is restricted to **near-identical text** (syndication groups) or a **single article**. It is next easiest with **hard partition keys plus complete-linkage verification**: same day, same speaker/stakeholder, and every pair judged the same. It is hardest for any **transitive cluster** (connected components, Leiden or MCL communities, average linkage over a threshold graph). Every documented failure in research (CLUST merging close dates) and in products (Google, GDELT criticism) comes from that last category. The value lost as merging tightens is mainly the "N articles / M portals" breadth, the single label, and timeline compactness. Over-splitting is tolerated in-house, so this cost is acceptable.

### Cited Findings
- Transitive clustering merges distinct events:
  - CLUST's MCL-on-threshold-graph "often merges articles from close dates … that would belong to separate events" — [Ghalandari & Ifrim 2020](https://aclanthology.org/2020.acl-main.122.pdf).
  - Clustering "can blend distinct storylines", and entity grouping "can merge related but separate storylines" — [GDELT 2021](https://blog.gdeltproject.org/?p=14006).
- The highest documented event purity comes from a narrow event definition: Story Forest's "highly similar information" events with a supervised pair classifier reach homogeneity 0.960 — [ar5iv](https://ar5iv.labs.arxiv.org/html/1803.00189).
- LLM pair-oracle membership beats one-shot LLM clustering on consistency (F1 87.26 ± 4.95 vs 56.65 ± 16.08), but it still uses components and a same-date filter — [Hu et al. 2024](https://aclanthology.org/2024.acl-long.390.pdf).
- Stakeholder-aware linking with an optional minimum of shared stakeholders is a published way to keep similar-but-distinct events apart, though the claim is unmeasured — [SUnSET](https://arxiv.org/html/2507.21903v3).
- Products choose low thresholds and theme-level stories (Particle 3 articles / 2 publishers; Perigon "event or theme") and make no purity claim — [Particle](https://intercom.help/particlenews/en/articles/10094099-particle-stories); [Perigon](https://perigon.io/docs/story-data).

### Inferences
Ranked design space (purity by construction → coverage and value):

| Unit | Purity by construction | Coverage / value | Cost | Precedent |
|---|---|---|---|---|
| U1. Single article (one row per central article) | Trivial (one source document) | Noisy, redundant, no N/M | ~0 | none as product; TLS "headline" ablations |
| U2. Syndication group (same day, text sim ≥ ~0.95 or same wire) + headline label | Near-guaranteed; fails only on threshold misfire | N/M reflects reprints only; many rows per occurrence | Low, no LLM | NewsCatcher 0.95 dedup, Perigon reprints |
| U3. Strict clique: same day + same speaker/stakeholder + every pair LLM-judged same occurrence (complete linkage) + generated label from members only | High if the judge is good; no chaining | Real multi-portal N/M; still splits follow-ups | O(k²) judge calls per day-bucket (small k per entity-day) | LLM-TLS pair oracle + same-date filter; SUnSET stakeholder rule |
| U4. Date-bucket item (entity-day) with list label | Pure only if the label enumerates; one row may hold 2 occurrences | Compact | Low | CLUST "one event per day", DATEWISE |
| U5. Transitive cluster ("moment", in-house today) | Not guaranteed; chaining | Best compactness and N/M | High | LLM-TLS, CLUST, Perigon, NewsCatcher 0.7 |
| U6. Story/thread with sub-event nodes | Pure only at node level | Best narrative | Highest | Story Forest, WCEP, Google Full Coverage |

- **Recommendation for a small team with a strict "never mix" guarantee: U2 or U3 as the core, plus Option B's "related coverage / follow-ups" links.**
  - The guarantee is stated about the core only.
  - Reactions, decisions that change, and conflicting counts on other days fall into *separate* rows by the day key.
  - Different speakers on one theme are split by the speaker/stakeholder key.
  - Same-day conflicting counts are the residual risk for U3. They are refused by requiring the label to state only what every member shares, or by dropping to U2 when the judge is unsure.
- **What is lost**: one "moment" no longer summarises a multi-day episode. That narrative value moves to a thread or story layer (U6) above the pure rows, where mixing is declared ("related") rather than asserted. This is how Story Forest and WCEP keep their atomic units pure.
- Using the TLS literature's date filter alone would still leave same-day mixing. The speaker/stakeholder key and complete linkage are what target the in-house failure list.

### Gaps
- No published system demonstrates ≥96% judged purity for a cross-portal occurrence unit with generated labels. Story Forest's 0.960 homogeneity is on Chinese news, uses a narrower "highly similar information" event and an older metric, and measures documents, not items.
- How many occurrences per entity-day exist in Indonesian news (which determines U3's judge cost and U4's mixing rate) needs an in-house count.
- No source quantifies the user-value loss of headline-only (U2) vs generated-label items on entity pages.

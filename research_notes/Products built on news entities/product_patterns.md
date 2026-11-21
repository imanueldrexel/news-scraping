# Product patterns built on a news corpus plus canonicalised entities (people, organisations, locations)

Scope note: 18 searches, no full-page fetches. Search snippets were summarised by the search tool. Facts below carry the URL they came from. Vendor numbers are marked as vendor claims. Items I know only from background knowledge (not verified in this session) appear only under Inferences, tagged **[unverified]**, or under Gaps.

Classification legend used throughout:
- **M** = needs only entity MENTIONS (article -> canonical entity, ideally with a salience/"aboutness" weight)
- **C** = needs CO-MENTIONS (entity pairs that appear in the same article/sentence/cluster, counted over time)
- **T** = needs TYPED relations (A owns B, A holds office X from-to, A charged by B)
- **T-ext** = typed relations exist but come from STRUCTURED external sources (registries, Wikidata, sanctions lists, parliament records), not from relation extraction over news text

---

## Q1. Entity / topic pages and entity timelines (Google News Full Coverage, NYT/BBC topic pages, Bloomberg-style company pages)

### Takeaway
Topic and person pages at scale are built from mention tags plus a controlled vocabulary (the "aboutness" of a story), not from typed relations. NYT ran ~25,000 topic pages, half fully automated, on top of rules-based tagging. BBC's Juicer exposed exactly four primitives: annotation, full-text search, concept search and **concept co-occurrence**. Class: **M** (page and timeline), **C** for the "related entities" rail.

### Cited Findings
- Google News has offered "Full Coverage", an in-depth overview of a major topic or ongoing story, since 2018, later surfaced in Search. It bundles headlines with explainers, interviews and in-depth reporting. — [Yahoo News / Engadget syndication](https://news.yahoo.com/google-news-full-coverage-search-context-184753747.html); [MakeUseOf](https://www.makeuseof.com/google-search-full-coverage-context-news/)
- Google says algorithms "analyze hundreds of different factors to identify and organize" stories. Its ranking factors are relevance, location, prominence, authoritativeness, freshness, usability and interests. Its "primary approach is to use technology to reflect the news landscape, and leave editorial decisions to publishers." — [Google: How news works](https://www.google.co.uk/search/howsearchworks/how-news-works); [Google blog: 5 facts](https://blog.google/products-and-platforms/products/news/how-google-news-works/)
- Google publisher Knowledge Panels (2017) show the topics a publisher commonly covers, its awards and its reviewed claims. They are algorithmic, and publishers cannot opt out. This is an entity page whose content is aggregated mention statistics. — [9to5Google](https://9to5google.com/2017/11/08/google-search-knowledge-panels-news-publications/); [SERoundtable](https://www.seroundtable.com/google-news-publisher-knowledge-graph-cards-24740.html)
- No public source explains how Full Coverage uses Knowledge Graph entities internally (see Gaps).
- NYT uses **rules-based categorization** ("rather than purely statistical tagging or hand tagging") on all content. Software suggests tags, the newsroom selects them and taxonomists check them, against a strict "aboutness" standard (tag only the story's focus). — [IPTC: Tagging tool at the NYT](https://iptc.org/news/metadata-and-the-tagging-process-at-the-new-york-times/); [Nieman Lab 2015](https://www.niemanlab.org/2015/07/the-new-york-times-built-a-robot-to-help-making-article-tagging-easier/)
- NYT tag metadata "goes back over 100 years" and "makes things like Times Topics pages possible". In 2011 there were about 25,000 topic pages, roughly half with some human curation and half purely automated. — [Nieman Lab 2011, John O'Neil interview](https://www.niemanlab.org/2011/02/the-context-based-news-cycle-editor-john-oneil-on-the-future-of-the-new-york-times-topics-pages/)
- NYT published its topic vocabulary as 23,376 SKOS concepts (2009), and the TimesTags API matched queries to the controlled vocabularies (since deprecated in favour of the Semantic API). — [inkdroid 2009](https://inkdroid.org/2009/08/18/new-york-times-topics-as-skos/); [API Evangelist](https://apis.apievangelist.com/store/timestags-api)
- BBC News Labs "Juicer": named entities were extracted from article text, matched to DBpedia concepts (people, places, organisations, topics) and exposed via a SPARQL-capable REST API. The API had four endpoints: **article semantic annotation, article full-text search, concept co-occurrence, concept search.** The archive size was about 500k articles (2013). — [OpenNews Source: European elections](https://source.opennews.org/articles/covering-european-elections-linked-data/); [BBC News Labs slides](https://www.slideshare.net/slideshow/bbc-juicerap-isatseedhackpaul-28043131/28043131); [OpenNews: linked data at BBC](https://source.opennews.org/articles/linked-data-bbc/)
- BBC's linked-data use of DBpedia for cross-domain entity pages dates to 2009. — [Springer: Media meets Semantic Web](https://link.springer.com/doi/10.1007/978-3-642-02121-3_53)

### Inferences
- Pattern P1 "entity page = header card + reverse-chronological article list + related-entity rail" needs only **M + C**. The header facts (office, party, ticker, HQ) are **T-ext** from Wikidata/registries, never extracted from news.
- The NYT "aboutness" rule is the key precision lever. A mention-only system should store a salience/aboutness flag (subject of story vs passing mention) so that pages and timelines list stories *about* the entity, not every passing mention. RavenPack's relevance score (Q3) is the same idea.
- Entity timeline (P2) = mention counts per day + top story-cluster per spike: **M only**. Labelling a spike needs a cluster headline, not a relation.
- **[unverified]** Bloomberg Terminal company pages (CN news function) and Reuters/Refinitiv company news pages filter news by ticker/RIC tags. These are mention tags assigned at publish time; relationships such as supply chain (Bloomberg SPLC) come from a separately curated dataset, not from news text extraction.
- **[unverified]** The Guardian's open API exposes `tags` (keyword, contributor, series) per article, and its topic pages are tag listings: mention class.

### Gaps
- How Google News Full Coverage clusters and selects (entity-based or embedding-based story clustering): no primary documentation found.
- Current NYT/BBC/Guardian topic-page pipelines (post-2016): only dated sources found. Juicer's current status is unknown.
- Bloomberg people/company page construction: not researched in this session.

---

## Q2. Co-occurrence / co-mention networks (GDELT GKG, Event Registry/NewsAPI.ai, Media Cloud, Diffbot)

### Takeaway
The largest open news-entity infrastructures are mention plus co-mention stores. GDELT explicitly frames a co-mention edge as "media contextualization", not a real-world relationship, and does no name normalisation. Event Registry canonicalises concepts to Wikipedia URIs and filters events by sets of co-present concepts. Diffbot adds per-entity sentiment on the MENTIONS edge. Class: **M + C**. The products on top are network visualisers, query filters and entity-scoped sentiment.

### Cited Findings
- GDELT GKG Network Visualizer: builds networks of person, organization, location or theme names from keyword-matched articles. Edge strength = how often two names appear together. It measures "**media contextualization**, or the degree to which the global news media refers to two names together over time." Outputs are Sigma.js in the browser or Gephi GEXF. — [GKG Network Visualizer](https://analysis.gdeltproject.org/module-gkg-network.html)
- Caveats stated by GDELT itself: "no name normalization is performed, so you may see multiple spellings or transliterations." The organisation field "will include multiple variants of an organizations name as well as generic names such as 'city council'." GKG coverage starts April 1, 2013. — [GKG Network Visualizer](https://analysis.gdeltproject.org/module-gkg-network.html)
- The GKG aims to "connect every person, organization, location, count, theme, news source, and event across the planet into a single massive network". GDELT's own blog calls it "extremely complex and requires highly advanced technical expertise". In GKG 2.1, 20 articles with identical extracted lists appear as 20 separate rows (no dedup by story). — [GDELT GKG blog](https://blog.gdeltproject.org/?p=57); [GDELT data](https://www.gdeltproject.org/data.html)
- GDELT Global Entity Graph (GEG) is a separate dataset built with Google Cloud Natural Language API entity extraction (11 billion entities). A GDELT post shows a co-occurrence graph built with one BigQuery SQL query plus Gephi. — [GDELT: Announcing GEG](https://blog.gdeltproject.org/?p=7992); [GDELT blog](https://blog.gdeltproject.org/?p=8075)
- Event Registry / NewsAPI.ai: "concept URIs are URLs of the corresponding Wikipedia pages". Wikipedia is the knowledge base for recognising concepts in articles. Events can be filtered by several `conceptUri`s, which must by default all be present (AND), switchable with `conceptOper=or`. There is also an `annotate` endpoint for entities and concepts. — [NewsAPI.ai Python SDK intro](https://newsapi.ai/intro-python); [Event Registry blog: semantic annotation](https://eventregistry.org/blog/use-of-semantic-annotation-in-news-monitoring-explained/); [apis.io Event Registry Articles API](https://apis.io/apis/event-registry/event-registry-articles-api/)
- Media Cloud's CLIFF-CLAVIN "parses news articles and pulls out people, organizations and places mentioned". Its output includes people, organisations and locations mentioned, plus the countries the text is "about" (geographic focus). It was built "to help drive the Media Cloud suite of media analysis tools". Media Cloud's stated purpose is studying "attention, representation, influence, and language" in online news. — [Northeastern: CLIFF-CLAVIN](https://dataculture.northeastern.edu/projects/cliff-clavin.html); [GitHub cliff-annotator](https://github.com/mediacloud/cliff-annotator); [MIT Media Lab paper](https://www.media.mit.edu/publications/cliff-clavin-determining-geographic-focus-for-news-articles/); [arXiv 2104.03702](https://arxiv.org/pdf/2104.03702)
- Diffbot: Article tags "are extracted by the Diffbot Natural Language API and linked to the Diffbot Knowledge Graph" and are queryable by `tags.label`. Article sentiment runs from -1 to 1. A Neo4j integration stores per-entity sentiment on the `MENTIONS` relationship (article)-[:MENTIONS {sentiment}]->(entity). The NL API also extracts "relationships/facts". A partner listing claims more than 1.6B articles in the KG (possibly outdated). — [Diffbot Article API docs](https://www.diffbot.com/docs/extract/article); [Raymond Camden tutorial](https://www.raymondcamden.com/2025/03/10/automating-and-responding-to-sentiment-analysis-with-diffbots-knowledge-graph); [Neo4j: crypto monitoring with NLP+KG](https://neo4j.com/blog/developer/monitoring-the-cryptocurrency-space-with-nlp-and-knowledge-graphs/); [Baeldung partner page](https://WWW.BAELDUNG.COM/partners-diffbot)

### Inferences
- Pattern P3 "who appears with whom" network explorer: **C only**, and GDELT ships it publicly while warning that an edge means co-coverage, not a relationship. This is the honest framing for a system whose typed relations are 57% precise: label edges "appear together in N articles", with the articles as evidence, never "linked to".
- Pattern P4 "Boolean entity query / multi-entity filter" (Event Registry AND/OR of conceptUris): **M only**, and canonical IDs (Wikipedia/Wikidata) are what make it work across spellings and languages.
- Pattern P5 "entity-scoped sentiment / tone" (Diffbot MENTIONS.sentiment, GDELT tone): attribute on the mention edge, **M** (plus a sentiment model, no relation extractor).
- GDELT's lack of normalisation is a documented weakness. A system that already canonicalises entities (aliases -> canonical entity) has a stronger co-mention graph than GDELT's public tools.

### Gaps
- Media Cloud's current (2023+ rebuilt) Search tool: whether it still exposes entity views. Not found.
- Event Registry's "related concepts" computation (likely co-occurrence-based): not confirmed in docs found.
- Diffbot's extracted "facts" (typed relations) precision on news: no figures found.

---

## Q3. Watchlists and alerts (Google Alerts, Talkwalker, Meltwater, Cision, Signal AI, Dataminr, RavenPack)

### Takeaway
Entity-based alerting is the most commercially proven pattern, and its whole value proposition is precision over keyword matching. Signal AI's own 2019 figure is Apple keyword 66% precise vs entity 98%. Noise is reduced with a per-entity relevance/salience score and a novelty/dedup score (RavenPack REL >= 75, ENS = 100), not with typed relations. Class: **M** (+ dedup/clustering). The event-type classification on top (e.g. "lawsuit", "M&A") is a per-article label, not an A->B relation.

### Cited Findings
- Signal AI (2019 Entities Report): AI recognises "any organisation, individual, location or event as an 'entity'". For Apple, keyword search precision was 66% vs 98% for entity matching. A keyword search needed 151 articles to yield 100 relevant ones, vs 102 with entities. (Vendor figure.) — [Signal AI Entities Report Apr 2019 (PDF)](https://www.signal-ai.com/wp-content/uploads/2019/06/Entities_Report_Apr_2019-2.pdf)
- A competitor comparison claims Signal AI is strongest for corporate comms/PR risk, and positions its own product as verifying company entities ("Apple the company vs apple the fruit"). This is competitor framing. — [Distill Intelligence comparison](https://www.distillintelligence.com/blog/signal-ai-vs-distill-intelligence)
- RavenPack News Analytics: **Relevance (REL)**, 0-100, "indicates how strongly a news story is linked with a particular firm". Academic users filter REL >= 75, "as is suggested by the RavenPack News Analytics guide". **Event Novelty Score (ENS)**, 0-100 over a 24-hour window: 100 = not covered by earlier news, lower = repeats. RavenPack frames relevance as separating an entity "actually involved in an event" from one "merely mentioned". It is distributed via WRDS over Dow Jones Newswires, WSJ and others. (The thresholds come from papers using the data, not the vendor guide directly.) — [arXiv 2307.02673](https://arxiv.org/pdf/2307.02673); [arXiv 2008.03600](https://arxiv.org/pdf/2008.03600); [Celent RavenPack profile](https://www.celent.com/solutions/676764665); [WRDS RavenPack doc](https://wrds-www.wharton.upenn.edu/documents/1395/RavenPack.pdf)
- Dataminr: alerts and event intelligence for financial services carry entity tags such as company names, plus event locations. First Alert (public sector) and corporate-security versions surface "physical-threat, disruption and duty-of-care alerts relevant to a customer's people, facilities and operations". The newer "Watchlist Agent" helps users create and refine watchlist settings. Claimed sources: more than 1M public data sources, multimodal. — [Dataminr financial services](https://www.dataminr.com/solutions/financial-services/); [Dataminr First Alert](https://dataminr.com/products/first-alert); [HPCwire/BigDataWire](https://www.hpcwire.com/bigdatawire/this-just-in/dataminr-advanced-for-corporate-security-brings-autonomous-real-time-intelligence-to-the-enterprise/)
- No detailed public spec of Dataminr alert fields (confidence, matched entity, source links) was found.
- Brandwatch "Signals" launched automated intelligence alerts (anomaly-driven). — [Brandwatch press release](https://www.brandwatch.com/press/press-releases/brandwatch-launches-signals-groundbreaking-automated-intelligence-alerts/)
- TheyWorkForYou (mySociety) keyword alerts: emails when a word or phrase is spoken in UK Parliament, checked once a day, with no account needed. Quotes are needed for phrases, otherwise both words anywhere trigger the alert (a documented noise source). Complex/grouped alerts were redesigned in Oct 2025. — [mySociety: email alerts](https://www.mysociety.org/2014/09/01/well-send-you-an-email-every-time-your-chosen-word-is-mentioned-in-parliament/); [mySociety: managing alerts](https://www.mysociety.org/2014/09/04/how-to-manage-your-theyworkforyou-alerts/); [mySociety 2025: improving alerts](https://www.mysociety.org/2025/10/23/improving-theyworkforyou-email-alerts/)

### Inferences
- Pattern P6 "entity watchlist digest/alert": the alert payload is (entity, headline, source, time, snippet, optional event-type and sentiment, cluster size). It needs **M** plus (a) salience/relevance per mention, (b) novelty/story-cluster dedup so one story fires once, and (c) optionally an event-type classifier per article. None of these is a typed relation.
- The 66% -> 98% Signal AI number is the strongest public argument that canonical entity linking (which this system already has) is the precision step that matters for alerts. Keyword alerts (Google Alerts **[unverified]**, TheyWorkForYou) are the baseline it beats.
- **[unverified]** Meltwater, Cision and Talkwalker monitoring dashboards: entity/keyword "searches" with Boolean operators, share-of-voice, sentiment and spike detection. All are mention/co-mention aggregates.
- **[unverified]** Google Alerts is keyword/query-based (not entity-ID-based) and delivers by email "as-it-happens / daily / weekly".
- For an Indonesian finance corpus, "ticker watchlist + daily digest with REL-like aboutness filter + story dedup" is directly analogous to RavenPack/Signal AI and needs nothing beyond mentions.

### Gaps
- No official current documentation on Meltwater, Cision, Talkwalker or Google Alerts noise-reduction mechanics was retrieved.
- Signal AI's current relevance model (post-2019) is undocumented publicly.
- Dataminr alert schema: not public.

---

## Q4. Adverse media / KYC screening (World-Check, Dow Jones R&C, ComplyAdvantage, LexisNexis, Sayari, Quantifind)

### Takeaway
Adverse media screening is a mention product (is this customer named in negative news?) plus a per-article *risk category* label. Its notorious problem is precision of name matching (identity), not relation typing. Vendors fix it by entity resolution against structured identity data (registries, DOB, nationality), not by relation extraction. Class: **M** + a risk-category classifier. The *relations* in KYC (ownership, PEP office) are **T-ext** from registries and Wikidata.

### Cited Findings
- Dow Jones Risk & Compliance identifies adverse media on companies "across 17 categories of reputational risk". It also has a Special Interest Persons set (corruption, financial crime: money laundering, fraud, tax evasion, theft). — [Dow Jones R&C fact sheet via SIFMA (2019 PDF)](https://www.sifma.org/wp-content/uploads/2019/01/Dow-Jones-Risk-Compliance-Solutions.pdf)
- Dow Jones Adverse Media Entities profiles list the categories a company has been linked to in news, with a Government Action identifier and **links to the underlying Factiva articles**. A third-party guide says the set launched August 2013. Category examples: Regulatory, Competitive/Financial. Scale: ~150,000 entity profiles (vendor figure via Swift). — [EasyAML knowledge base](https://knowledge.easyaml.com/how-does-adverse-media-checks-work-for-entities); [Swift resource](https://swift.com/swift-resource/22066/download); [SoftwareReviews](https://www.softwarereviews.com/products/dow-jones-risk-compliance)
- False positives: online/adverse-media searches "can generate up to 90% false positives" (RelyComply analysis reported by FinTech Global; method not seen). — [FinTech Global, Sep 2026](https://fintech.global/2026/09/14/poor-adverse-media-screening-is-fuelling-aml-false-positives/)
- Quantifind: sanctions screening may produce "one true name match for every 10,000 hits". Negative news is harder because one article mentioning a name "can imply a wide range of risk". (Vendor blog.) — [Quantifind: The trouble with negative news](https://www.quantifind.com/blog/the-trouble-with-negative-news)
- LexisNexis: entity resolution shifts screening "from quantity of alerts to quality", bringing relevance and match precision. No quantified reduction is given. — [LexisNexis Risk: entity resolution & false positives](https://risk.lexisnexis.com/insights-resources/article/entity-resolution-redefining-false-positive-problem)
- Sayari resolves identity through corporate registry data *before* matching adverse media, "eliminating false positives from common names or similar business names". It claims 61% of findings appear in structured records before media coverage (vendor timing claim). — [Sayari Enterprise Adverse Media](https://sayari.com/enterprise/adverse-media/)
- A 2025 US patent (12,481,667) covers "contextualized entity resolution and sentiment analysis in adverse media screening", claiming a "substantial reduction in false positives". No numbers are given. — [USPTO OG](https://patentsgazette.uspto.gov/week47/OG/html/1540-4/US12481667-20251125.html)

### Inferences
- Pattern P7 "negative-news screen for a named entity" = mention lookup + per-article risk-category tag (17 categories at Dow Jones) + link to source articles. The category describes the *article/event* ("fraud", "regulatory"). It is not an A->B triple. It works without typed relation extraction.
- Where an adverse-media product *does* say "A was charged by B", a human analyst writes the profile (Dow Jones/World-Check are researcher-curated **[unverified for World-Check]**), not automatic relation extraction. This supports keeping typed relations human-reviewed or registry-sourced.
- The precision problem vendors report is the same as entity linking in this system: common names and similar company names. Canonicalisation against a listed-company table (IDX tickers) is the Sayari-style fix.
- **[unverified]** ComplyAdvantage and Refinitiv World-Check also publish adverse-media categories and PEP/sanctions profiles. Their ownership graphs (UBO) come from registries.

### Gaps
- No independent, peer-reviewed false-positive rate for adverse media screening found; every number is a vendor claim.
- World-Check and ComplyAdvantage: not researched this session (no sources retrieved).
- The full current Dow Jones 17-category list was not retrieved.

---

## Q5. Investigative journalism tools (OCCRP Aleph, ICIJ Datashare, Linkurious, OpenSanctions, LittleSis, FollowTheMoney)

### Takeaway
There are two families. (a) **Document/NER tools** (ICIJ Datashare, Aleph's document side) run on mentions only: highlight, filter by entity, cross-reference names across datasets. (b) **Power-mapping graphs** (LittleSis, OpenSanctions, FtM ownership/directorship) are typed, but the types come from structured records or human entry, never from automatic relation extraction over news. Class: (a) **M + C**, (b) **T-ext / T-human**.

### Cited Findings
- ICIJ Datashare "automatically detects, highlights and extracts names of people, locations and organizations in documents, as well as email addresses". Users filter documents by which named entities are mentioned. The NER pipelines are CoreNLP, Ixa Pipes and MITIE, with categories ORGANIZATION/PERSON/LOCATION. The 2019 roadmap listed NER-error editing and entity export as upcoming. A Neo4j plug-in builds a graph "powered by named entities" from indexed documents (a co-mention graph). — [ICIJ Datashare FAQ](https://www.icij.org/inside-icij/2019/11/what-is-datashare-frequently-asked-questions-about-our-document-analysis-software/); [ICIJ datashare-docs](https://github.com/ICIJ/datashare-docs); [ICIJ Pandora Papers platform](https://www.icij.org/investigations/pandora-papers/we-wouldnt-have-been-able-to-do-pandora-papers-without-it-the-powerful-platform-behind-icijs-biggest-investigations/)
- OpenSanctions used Datashare to sanctions-check a document leak, i.e. mention extraction plus a name match against a structured list. — [OpenSanctions: Using Datashare](https://www.opensanctions.org/articles/2021-11-14-datashare)
- OCCRP Aleph cross-referencing compares entities (people, companies) in a collection against all other collections, on the FollowTheMoney model. It runs on user trigger, and automatically for edited entities in investigations. The similarity model uses name fingerprints, trained on "real-world training data and manual judgements by journalists". OCCRP notes that matching DOB, nationality or tax number helps confirm identity, and that "Donald John Trump" can be two people. Matches are stored in a separate Elasticsearch index. Legacy open-source Aleph was sunset, and Aleph Pro (a rewrite) was released December 2025 with cross-script transliterated search. — [Aleph docs: cross-referencing](https://docs.aleph.occrp.org/developers/explanation/cross-referencing); [GIJN: Aleph Pro tutorial](https://gijn.org/stories/aleph-pro-tutorial-occrp-updated-investigative-data-platform/); [GIJN: knowledge graphs for investigative reporters](https://gijn.org/stories/heres-why-investigative-reporters-need-to-know-knowledge-graphs/)
- OpenSanctions deduplication of companies and people across sources is "a natural extension on top of FollowTheMoney". — [OpenSanctions: deduplication](https://www.opensanctions.org/articles/2021-11-11-deduplication)
- OpenSanctions PEP model: Person -> **Occupancy** (with period) -> Position. A Person gets topic `role.pep` once linked to a qualifying Position. Wikidata holds this as "position held" (P39) on the person. Positions are curated (national legislatures, cabinets, senior administrative roles), and former holders stay listed for a period. The data is updated daily, ~183k-246k entities depending on snapshot. The enricher matches records against Wikidata, with human-reviewed write-back. A March 2026 tool ("PoliLoom") fills gaps in Wikidata political data. — [OpenSanctions PEP methodology](https://www.opensanctions.org/docs/coverage/pep/methodology/); [Wikidata PEPs dataset](https://www.opensanctions.org:443/datasets/wd_peps/); [zavod Wikidata docs](https://zavod.opensanctions.org/wikidata/); [OpenSanctions 2026 PoliLoom](https://www.opensanctions.org/articles/2026-03-24-poliloom); [EveryPolitician on Wikidata](https://everypolitician.org/about/contribute/wikidata)
- LittleSis ("who-knows-who at the heights of business and government", Public Accountability Initiative) uses **12 relationship categories**, including Position (any title in an org hierarchy, e.g. board member), Ownership (person/org -> org: proprietor, LP, shareholder), Membership (member without position) and Donation/Grant. Bellingcat lists person-page relations as business positions, board memberships, campaign contributions, schools, holdings and family. The relations are human-entered, with source links, and number about 1.8M in an older snapshot. — [LittleSis help: relationships](https://littlesis.org/help/relationships); [LittleSis help: new relationship](https://littlesis.org/help/new_relationship); [Bellingcat toolkit: LittleSis](https://bellingcat.gitbook.io/toolkit/more/all-tools/littlesis); [LittleSis about](https://littlesis.org/database/about)

### Inferences
- Pattern P8 "entity-filtered document search with highlighted names" (Datashare): **M only**.
- Pattern P9 "cross-reference my entities against a watch list / other datasets" (Aleph xref, OpenSanctions on Datashare): **M + entity resolution**. Precision comes from the name-matching model plus identifying attributes, not relations.
- Pattern P10 "power map / who-knows-whom" (LittleSis): **T**, but crowdsourced or researcher-entered with a citation per edge. Its quality bar is that every typed edge has a human and a source. That suggests a hybrid for a 57%-precision extractor: LLM *proposes* typed edges, a human accepts them, and only accepted edges are shown as typed.
- OpenSanctions' Occupancy model is the template for "office held" facts. They come from Wikidata P39 and official lists (**T-ext**), never from news text.
- **[unverified]** Linkurious is a graph-visualisation/investigation front-end (used by ICIJ for Panama Papers) over whatever graph is loaded. It does not extract relations. Its typed edges came from the leaked registry data (officer_of, intermediary_of).

### Gaps
- Linkurious: no source retrieved this session.
- FollowTheMoney full schema (Ownership, Directorship, Family, Associate, Sanction, etc.) not fetched. Only indirect references.
- Precision figures for Aleph cross-referencing: none found.

---

## Q6. Story clustering by entity, "related" lines in newsletters (Axios, Morning Brew, Semafor, The Browser), entity-based recommendation

### Takeaway
I found no public documentation that Axios, Morning Brew, Semafor or The Browser generate "related" lines from entity graphs. These are editor-written products. The automatable analogues are entity-overlap story linking (BBC Juicer co-occurrence, NYT tag-based topic pages, Event Registry events defined by shared concepts) and novelty scoring (RavenPack ENS). Class: **M + C**.

### Cited Findings
- BBC Juicer annotated each article "with DBpedia concepts, events and storylines", i.e. stories were grouped by shared concepts. — [OpenNews Source: European elections linked data](https://source.opennews.org/articles/covering-european-elections-linked-data/); [BBC News Labs slides](https://www.slideshare.net/slideshow/bbc-juicerap-isatseedhackpaul-28043131/28043131)
- Event Registry's event objects are clusters of articles. They are queryable by sets of concepts that must all be present (AND by default). — [NewsAPI.ai SDK](https://newsapi.ai/intro-python)
- RavenPack ENS: 100 = first story on the event in 24h, lower = repeat. Used to suppress repeats. — [arXiv 2307.02673](https://arxiv.org/pdf/2307.02673)
- NYT topic pages are tag listings, about half automated (2011). — [Nieman Lab 2011](https://www.niemanlab.org/2011/02/the-context-based-news-cycle-editor-john-oneil-on-the-future-of-the-new-york-times-topics-pages/)
- GDELT GKG has no story-level dedup (20 identical articles = 20 rows). This is why products on GDELT must cluster themselves. — [GDELT GKG](https://blog.gdeltproject.org/?p=57)

### Inferences
- Pattern P11 "Terkait / Related: earlier stories on the same entities" = stories sharing >= k salient canonical entities within a time window, ranked by overlap x recency: **M + C**. This is exactly the "Terkait" line the owner kept after G2 failed.
- Pattern P12 "follow an entity" recommendation (Google News "Follow" topic **[unverified]**; NYT "Follow" topics **[unverified]**): **M only**.
- Pattern P13 "continuing story / arc" detection (novelty vs continuation): story clustering plus entity overlap over days, **M + C**. RavenPack's ENS is a shipped example of the novelty half.
- **[unverified]** Axios "Go deeper" links and Semafor's "Signals"/"The View from" sections are editor-curated. Morning Brew and The Browser are human-curated. No evidence was found that any of them uses relation extraction.

### Gaps
- No primary source on how Axios, Morning Brew, Semafor or The Browser build related links. No sources retrieved for these four in this session.
- Google News "Follow" / NYT follow-topic mechanics: not verified.

---

## Q7. Fact-checking and claim tracking with entities (Full Fact, ClaimBuster, Logically)

### Takeaway
Full Fact's shipped tools match repeated claims by combining embedding similarity with **shared entity mentions** (people, places, organisations linked to Wikidata) and attribute each claim to its speaker and party. No typed relation extraction is required. Class: **M** (entity overlap as a matching feature) + speaker attribution.

### Cited Findings
- Full Fact AI claim matching: an LLM turns claims and sentences into comparable vectors, then a neural network estimates the probability that two items match. — [Full Fact: How AI can help fact checkers (2025)](https://fullfact.org/blog/2025/feb/how-ai-can-help-fact-checkers/); [Full Fact AI](https://fullfact.org/ai/)
- The tools identify people, places and organisations, linking them to external URIs/Wikidata. They note who made each claim and their party, and combine semantic similarity with shared mentions of the same entities. — [Full Fact AI about](https://fullfact.org/ai/about); [Full Fact: towards a common definition of claim matching](https://fullfact.org/blog/2021/oct/towards-common-definition-claim-matching/); [Full Fact: global AFC](https://fullfact.org/blog/2020/jul/afc-global/)
- Monitoring covers daily newspapers, TV, radio, online video, social media and Hansard: about a third of a million sentences per weekday, up to "100,000 potential claims a day". Published fact-checks are added and matched against new media daily. — [Full Fact AI](https://fullfact.org/ai/); [Full Fact: 100,000 claims a day](https://fullfact.org/blog/2021/apr/ai-google-100000--claims-day/)
- Track record: supported fact-checkers in 12 national elections through 2024. In 1,540 UK candidates' Facebook posts it found more than 300 repeats of misleading claims. — [Full Fact: election claims](https://fullfact.org/politics/ai-tools-spot-misleading-election-claims/); [Nieman Lab 2026](https://niemanlab.org/2026/06/full-fact-is-battling-ai-generated-elections-content-with-ai-tools-of-its-own)
- Full Fact positions the tools as an aid to human fact-checkers, not a replacement. — [Full Fact AI about](https://fullfact.org/ai/about)

### Inferences
- Pattern P14 "claim/quote tracker per entity" (what did X say, has it been said before) = speaker attribution (person mention + "said" cue) + claim clustering. Speaker attribution is the one narrow "typed" link (speaker-of-quote) that is much easier and more precise than open relation typing.
- **[unverified]** ClaimBuster (UT Arlington) scores sentences for check-worthiness and does not need entities. Logically's products (now partly wound down **[unverified]**) combined claim detection with narrative clustering.

### Gaps
- ClaimBuster and Logically: no sources retrieved this session.
- Precision of Full Fact's entity linking: not published in the sources found.

---

## Q8. Wikidata / entity linking as a product feature

### Takeaway
Linking canonical entities to Wikidata/Wikipedia IDs is a shipped feature in Event Registry (concept URI = Wikipedia URL), BBC (DBpedia), Full Fact (Wikidata) and OpenSanctions (Wikidata PEPs). It buys disambiguation, cross-language matching and *typed facts for free* (office held, party, DOB), because those facts are curated in Wikidata, not extracted from news. Class: **T-ext**. This is the main way shipped products show typed facts without trusting relation extraction.

### Cited Findings
- Event Registry concept URIs are Wikipedia page URLs, used as filters across languages. — [NewsAPI.ai SDK](https://newsapi.ai/intro-python)
- BBC Juicer matched extracted entities to DBpedia concepts. — [OpenNews Source](https://source.opennews.org/articles/covering-european-elections-linked-data/)
- Full Fact uses Wikidata linking for entity identification. — [Full Fact AI about](https://fullfact.org/ai/about)
- OpenSanctions imports people holding Wikidata positions classed as PEP positions (P39 "position held" with occupancy dates). It enriches records by matching against Wikidata, with human-reviewed write-back. Wikidata "contains many gaps in its political data" (2026). — [zavod Wikidata](https://zavod.opensanctions.org/wikidata/); [OpenSanctions PEP methodology](https://www.opensanctions.org/docs/coverage/pep/methodology/); [OpenSanctions 2026 PoliLoom](https://www.opensanctions.org/articles/2026-03-24-poliloom)
- Diffbot links article tags to its own Knowledge Graph (a proprietary Wikidata analogue). — [Diffbot Article API](https://www.diffbot.com/docs/extract/article)

### Inferences
- Pattern P15 "entity card enrichment" (photo, office held with dates, party, DOB, company ticker, sector): **T-ext**. For Indonesian entities, sources are Wikidata (officials, ministers, DPR members, with gaps likely larger than for the UK/US), the IDX listed-company table (tickers, sectors), and the AHU/OSS company registries for ownership. **[inference]**
- Pattern P16 "disambiguation by linked ID" (two people with the same name): the OCCRP Donald Trump example shows why DOB/nationality from the linked record matters. **M + T-ext attributes**.

### Gaps
- Wikidata coverage of Indonesian officials and companies: not measured in this session.

---

## Q9. Political-influence maps, politician trackers (TheyWorkForYou, OpenSecrets, Politico Pro), economy/sector news heat maps

### Takeaway
Politician trackers are built on *structured official records* (votes, speeches, donations, lobbying filings), with news as at most a secondary layer. Their typed relations are **T-ext** (donor -> recipient from election filings). The news-native part is mention alerting (TheyWorkForYou keyword alerts). Sector heat maps are aggregations of mention counts and sentiment per entity grouped by sector: **M** + a sector attribute from the ticker table.

### Cited Findings
- TheyWorkForYou sends a daily email when a chosen word or phrase is spoken in Parliament, plus "how your MP voted" alerts. Data source: Hansard and official votes. — [mySociety: keyword alerts](https://www.mysociety.org/2014/09/01/well-send-you-an-email-every-time-your-chosen-word-is-mentioned-in-parliament/); [mySociety: how your MP voted in your inbox](https://www.mysociety.org/2018/12/05/how-your-mp-voted-in-your-email-inbox/); [mySociety 2025 update](https://www.mysociety.org/2025/10/23/theyworkforyou-update-a-richer-view-of-parliament/)
- LittleSis records campaign contributions and board positions as typed relations from filings and human research. — [Bellingcat toolkit](https://bellingcat.gitbook.io/toolkit/more/all-tools/littlesis)
- OpenSanctions also tracks state-owned-enterprise board members and executives as PEPs (the `wd_soe` dataset): typed person -> position at SOE, from Wikidata. — [OpenSanctions wd_soe](https://www.opensanctions.org/datasets/wd_soe/)
- RavenPack-style entity sentiment/relevance per company is used academically to build firm-level news panels (e.g. nowcasting P/E ratios). This is the data shape behind company/sector news heat maps. — [arXiv 2307.02673](https://arxiv.org/pdf/2307.02673)

### Inferences
- Pattern P17 "politician/official tracker page" (mentions over time, quotes, co-mentioned orgs, office held): **M + C** for the news part, **T-ext** for office/party (Wikidata/KPU/DPR). For Indonesia, the analogues are DPR/KPU records and LHKPN wealth reports. **[inference, not researched]**
- Pattern P18 "sector/company news heat map" (tile per ticker, colour = mention volume or sentiment delta, grouped by IDX sector): **M** + sector from the listed-company table. No relations needed.
- **[unverified]** OpenSecrets (US) donor/lobbying maps come from FEC and LDA filings (typed, structured). Politico Pro trackers combine reporter-written coverage with legislative data. Neither uses news relation extraction.

### Gaps
- OpenSecrets and Politico Pro: no sources retrieved this session.
- No shipped "news heat map by sector" product was verified (Finviz-style maps are price-based **[unverified]**).

---

## Q10. Classification summary: which patterns work WITHOUT trustworthy typed-relation extraction

### Takeaway
Of the 18 patterns catalogued, 15 work from mentions and co-mentions alone (plus salience, novelty and an article-level event/risk category). The patterns that show typed relations in shipped products (power maps, ownership/UBO, PEP office, donor maps) get them from structured records or human curation, not from automatic relation extraction over news. None of the shipped products found relies on LLM- or NLP-typed relations from news text as a user-facing fact. Diffbot extracts "facts" but publishes no precision figures. GDELT explicitly labels co-mention as "media contextualization" rather than a relationship.

### Cited Findings
- GDELT: a co-mention edge = "degree to which the global news media refers to two names together". — [GKG Network Visualizer](https://analysis.gdeltproject.org/module-gkg-network.html)
- Signal AI: entity matching (mention-level) is 98% vs 66% precise for keywords. — [Signal AI Entities Report 2019](https://www.signal-ai.com/wp-content/uploads/2019/06/Entities_Report_Apr_2019-2.pdf)
- RavenPack: relevance separates "involved" from "merely mentioned", and novelty separates new from repeat. Both are mention-level scores. — [Celent](https://www.celent.com/solutions/676764665)
- LittleSis typed relations are human-entered with sources. OpenSanctions typed office-holding comes from Wikidata/official lists with human-reviewed enrichment. — [LittleSis help](https://littlesis.org/help/new_relationship); [zavod Wikidata](https://zavod.opensanctions.org/wikidata/)
- Dow Jones adverse media profiles: category labels + links to the Factiva articles. — [EasyAML](https://knowledge.easyaml.com/how-does-adverse-media-checks-work-for-entities)

### Inferences
Catalogue (pattern -> class -> examples):

| # | Pattern | Class | Shipped examples (this session's evidence) |
|---|---|---|---|
| P1 | Entity/topic page (card + article list + related rail) | M (+C rail, T-ext card) | NYT Times Topics; BBC Juicer/DBpedia; Google publisher knowledge panels |
| P2 | Entity timeline / attention over time | M | Media Cloud (attention studies); GDELT timelines |
| P3 | Co-mention network explorer | C | GDELT GKG Network Visualizer; Juicer concept co-occurrence; Datashare Neo4j plug-in |
| P4 | Boolean multi-entity query | M | Event Registry conceptUri AND/OR |
| P5 | Entity-scoped sentiment/tone | M (+sentiment model) | Diffbot MENTIONS.sentiment; RavenPack |
| P6 | Entity watchlist alert / digest | M + salience + novelty | Signal AI; RavenPack REL/ENS; Dataminr entity tags; TheyWorkForYou (keyword) |
| P7 | Adverse-media screen | M + article risk category | Dow Jones R&C (17 categories); Sayari; LexisNexis |
| P8 | Entity-filtered document search | M | ICIJ Datashare |
| P9 | Cross-reference against lists/datasets | M + entity resolution | OCCRP Aleph xref; OpenSanctions on Datashare |
| P10 | Power map / who-knows-whom | T (human/registry) | LittleSis (12 categories); OpenSanctions graph |
| P11 | "Related / Terkait" story links | M + C | Juicer storylines; NYT tags |
| P12 | Follow-an-entity feed | M | NYT/Google follow **[unverified]** |
| P13 | Continuing-story / novelty detection | M + C + clustering | RavenPack ENS; Event Registry events |
| P14 | Claim/quote tracker per speaker | M + speaker attribution | Full Fact AI |
| P15 | Entity card enrichment (office, party, DOB, ticker) | T-ext | OpenSanctions Wikidata PEPs; Event Registry Wikipedia URIs |
| P16 | Disambiguation by linked ID | M + T-ext attributes | Aleph (DOB/nationality); Sayari registry-first |
| P17 | Politician/official tracker | M + C (news), T-ext (office) | TheyWorkForYou; OpenSanctions PEP |
| P18 | Company/sector news heat map | M + sector attribute | RavenPack firm panels (academic use) |

- Only P10 needs typed relations as the *product*, and every shipped instance sources them from registries, filings or humans. With 57% typed-relation precision, P10 should be built only from registry/Wikidata data, or as LLM-proposed and human-accepted edges.
- The cheap precision levers shipped products actually use are: canonical entity IDs (Signal AI 66% -> 98%), a per-mention aboutness/relevance score (NYT "aboutness", RavenPack REL >= 75), novelty/dedup (RavenPack ENS, story clustering), and identity attributes for disambiguation (Aleph, Sayari).
- Co-mention edges are safe to show when labelled as co-coverage with the articles as evidence (GDELT's framing). They become misleading when labelled as a relationship type.

### Gaps
- No shipped product was found that publishes precision for automatically extracted typed relations from news. Absence of evidence, not proof that none exists. Diffbot, Bloomberg and Refinitiv/LSEG may have internal figures.
- Not researched this session (no sources retrieved): Google Alerts, Talkwalker, Meltwater, Cision, ComplyAdvantage, Refinitiv World-Check, Linkurious, Axios, Morning Brew, Semafor, The Browser, ClaimBuster, Logically, OpenSecrets, Politico Pro, Bloomberg people/company pages, academic surveys on news knowledge graphs.

# Entity linking and co-mention networks from news: methods, pitfalls, evaluation

Scope: how to make mention- and co-mention-based features trustworthy on an existing entity knowledge base (persons/orgs/locations extracted per article by an LLM, canonicalised through an alias table), for Indonesian news, built cheaply by one developer. Numbers are given where a source measured them; anything not measured is marked as an inference or a gap.

Research budget note: about 25 tool calls. Several primary pages (GDELT network module, PNAS disparity-filter page, Media Cloud docs) could not be fetched (404/403), so a few GDELT claims below rest on search-result snippets and are flagged as such.

## 1. Co-mention noise: how much is meaningful, and which association measures and windows filter it

### Takeaway
Raw article-level co-occurrence is dominated by hubs and by incidental mentions. No source measured "fraction of raw news co-occurrences that are meaningful" directly, but every measured comparison points the same way: narrower windows (sentence or clause) raise precision at a recall cost, and statistical filtering against a null model (NPMI/PMI with a frequency floor, log-likelihood, or a backbone method such as the disparity filter) removes most edges while keeping most of the weight. The disparity filter typically keeps only 10-30% of edges while retaining 50-95% of total weight.

### Cited Findings
**Window size (measured, biomedical text mining; no equivalent news measurement found):**
- Gene-drug relations: abstract-level co-occurrence gave 48.6% precision / 100% recall; sentence-level 58.5% / 70.8%; clause-level 64.5% / 53.7%. Precision rises as the window narrows and recall falls. — [PMC4095990 Table 2](https://pmc.ncbi.nlm.nih.gov/articles/PMC4095990/table/T2) (search-result summary of the table; the table page itself was not opened)
- Protein-residue associations: abstract-level 57.1% P / 100% R / 72.7% F; sentence-level 63.5% P / 84.8% R / 72.6% F. F-measure is the same; the choice is a precision-vs-recall trade, not a free win. — [J Biomed Semantics 2012, Table 5](https://jbiomedsem.biomedcentral.com/articles/10.1186/2041-1480-3-S3-S2/tables/5) (search-result summary)
- Same-sentence pairs had a ceiling of about 74% recall in a protein-location corpus (LocText), so a sentence window alone caps recall. — [TUM document (LocText)](https://mediatum.ub.tum.de/doc/1485633/document.pdf) (search-result summary; attribution to this exact PDF is uncertain)
- CoCoScore (Junge and Jensen) scores each sentence-level co-mention with a learned context model and then aggregates corpus-wide, explicitly because plain co-mention counting ignores context and gives low precision; STRING uses a related approach. — [CoCoScore, bioRxiv](https://www.biorxiv.org/content/10.1101/444398v1.full.pdf)
- "Who You Elect" (politician networks from US news) records co-mentions in three bands, same sentence, within 3 sentences, and further in the same article, and proposes a "Combined" metric that penalises "near" and "same article" co-mentions relative to same-sentence ones (boosting = combined co-occurrences / same-article co-occurrences). It includes no quantitative evaluation; the authors say earlier work evaluated against "a small hand-crafted Policy Network" and that this "does not scale as an evaluation approach". — [Who You Elect, CEUR-WS Vol-1831 paper 3](https://ceur-ws.org/Vol-1831/paper_3.pdf) (full text read)

**What raw article-level networks look like:**
- Reuters-21578 person network (people linked if in the same article): small-world, power-law degree distribution, disconnected with power-law component sizes. Keeping only "strong ties" leaves a star topology. Hubs are mostly US senators and corporate chairs. Rankings by degree/citation correlated with Wikipedia coverage at only "up to medium" Spearman correlation, and PageRank did consistently worse. — [Co-occurrence Network of Reuters News, arXiv 0712.2491](https://arxiv.org/abs/0712.2491)
- GDELT GKG networks count how often two names appear in the same article, with a "Number Articles" weighting option. The GDELT documentation reportedly says its organisation recogniser is "specifically tuned to err on the side of inclusion", i.e. it favours recall, so spurious organisation nodes should be expected. — [GDELT GKG Network Visualizer](https://analysis.gdeltproject.org/module-gkg-network.html) (snippet only; the page now returns 404)
- GKG 2.1 no longer clusters documents with identical metadata, so syndicated copies appear as separate rows and inflate counts unless deduplicated. — same GDELT source (snippet only)
- A 2026 preprint comparing reconstructed and native GKG records found article-level macro F1 of about 0.59 for persons and about 0.33 for organisations. Organisations are the noisiest entity type. — [arXiv 2610.35358](https://arxiv.org/pdf/2610.35358) (search snippet only, paper not opened)
- An audience-overlap network of news outlets filtered with PMI and backbone extraction kept only a small share of explanatory structure: the best models explained 16% of the data, much less when only the strongest overlaps were kept. — [PNAS study, PMC7682382](https://pmc.ncbi.nlm.nih.gov/articles/PMC7682382/figure/fig04) (snippet)

**Association measures:**
- NPMI ranges over [-1, +1]: -1 means never co-occurring, 0 independence, +1 complete co-occurrence (Bouma 2009, GSCL). — [Wikipedia: Pointwise mutual information](https://www.Wikipedia.org/wiki/Pointwise_Mutual_Information)
- SoftNER treats entity pairs co-occurring in a sentence as candidate relations, scores them by NPMI and drops pairs with NPMI below 0 as noise. — [SoftNER, arXiv 2101.05961](https://arxiv.org/pdf/2101.05961)
- PMI and likelihood ratio surface different pairs: in the Lokahi prototype the likelihood ratio reached more specific terms than PMI. MI is very close to "lift" in data mining. — [Lokahi, arXiv 2201.05327](https://arxiv.org/pdf/2201.05327)
- PMI implicitly assumes words are generated independently within a document, which biases it with span length. A document-level significance measure has been proposed to correct this. — [Improving PMI by incorporating significant co-occurrence, arXiv 1307.0596](https://arxiv.org/pdf/1307.0596)
- Pecina (2005) evaluated 84 collocation association measures with precision-recall curves; Krenn and Evert (2001) compared MI, Dice, chi-squared and log-likelihood. No single measure wins everywhere. — [Pecina, ACL P05-2003](https://preview.aclanthology.org/moar-dois/P05-2003.pdf); [MWE 2009 paper](https://www.comp.nus.edu.sg/~kanmy/papers/mwe09a.pdf)

**Null models and backbone extraction:**
- For time-varying entity networks from two years of financial news (50 sovereign-bond countries), co-occurrences were kept only when significantly above a null model built from entity occurrence counts (close to a configuration model and fast enough for streaming). The news networks had a "relatively small, but significant overlap" with networks built from CDS-spread correlations. This is one of the few external validations of news co-mention edges against non-text ground truth. — [Extraction of Temporal Networks from Term Co-occurrences, arXiv 1406.5323](https://arxiv.org/abs/1406.5323)
- A named-entity network study links entities only when their co-occurrence exceeds that of shuffled texts. — [Network analysis of named entity co-occurrences, arXiv 1509.05281](https://arxiv.org/pdf/1509.05281) / [EPL 2016](https://epljournal.edpsciences.org/articles/epl/abs/2016/11/epl17918/epl17918.html)
- Disparity filter (Serrano, Boguna, Vespignani 2009). For node i with degree k and normalised weight p_ij = w_ij / s_i: alpha_ij = 1 - (k-1) * integral_0^{p_ij} (1-x)^{k-2} dx, and the edge is kept if alpha_ij < alpha for either endpoint. An edge to a degree-1 node is judged at the other endpoint. For the airport network, alpha in [0.01, 0.5] is called optimal. — [arXiv 0904.2389 (HTML)](https://arxiv.org/html/0904.2389v1)
- Disparity filter retention (Table 1). US airports: alpha=0.2 keeps 94% of weight, 77% of nodes, 24% of edges; alpha=0.05 keeps 83/66/17%; alpha=0.01 keeps 65/59/12%. Florida Bay food web: alpha=0.2 keeps 90/98/31%; alpha=0.05 keeps 72/97/16%. A global weight threshold "is not able to maintain the majority of the nodes" at similar weight or edge fractions. — [arXiv 0904.2389](https://arxiv.org/html/0904.2389v1) (column alignment was reconstructed from the text)
- Simple global weight thresholds bias a political network toward already highly connected nodes; the disparity filter judges each edge against its endpoints' own connections. — [Brazilian Chamber of Deputies network, arXiv 1909.02346](https://arxiv.org/pdf/1909.02346)

### Inferences
- For news, a defensible default is: count co-mentions per **distinct article** (deduplicate syndicated copies first), require a minimum support (for example at least 3 to 5 articles from at least 2 outlets), score by NPMI or log-likelihood, and rank by NPMI only above the support floor. PMI/NPMI overrate rare pairs; LLR overrates frequent pairs; a support floor plus NPMI is the usual compromise. This is standard practice, not measured on news here.
- Sentence-level co-mention needs mention offsets. If the LLM extraction stores only per-article entity lists, only article-level windows are possible without re-processing. Article-level co-mention will be noisier than the 48.6%-precision abstract window in the biomedical table, because news articles are far longer than abstracts (inference).
- Hub entities (Jokowi, Prabowo, Indonesia, Jakarta, Pemerintah, DPR) will dominate raw counts the way US senators did in Reuters. Either normalise by marginal frequency (NPMI, lift, disparity filter) or exclude location and generic-government nodes from "connection" features.
- The disparity filter is cheap (one pass per node, closed form for alpha_ij = (1-p_ij)^(k-1)) and runs in SQL or pandas. It suits a "who is unusually connected to X" view better than a global threshold.
- Organisations are the weakest node type in GDELT. The same is likely true of LLM-extracted orgs (generic "pemerintah", "polisi", ministries under several names), so org edges deserve the strictest filter.

### Gaps
- No source measured, for news, what fraction of raw article-level co-mention pairs a human would call a meaningful relationship. This needs a local hand check (see section 5).
- No head-to-head news evaluation of NPMI vs LLR vs Jaccard vs disparity filter against human labels was found.
- Media Cloud documentation was not reached. Its entity and co-occurrence recommendations are unknown.
- No sourced recommendation on time decay (half-life) for news co-mention weights was found.

## 2. Detecting a "new" or "rising" connection

### Takeaway
Burst detection on entity pairs is feasible and cheap, but its parameters have no principled automatic setting, and spurious bursts are common. Treat it as a candidate generator for review, not an alert. No published reliability numbers exist for "rising relationship" detection in news.

### Cited Findings
- Kleinberg's burst model treats a term's arrival rate as switching between hidden states. It runs on every term, including stop words, so it must sit in a preprocessing pipeline. — [Kleinberg KDD 2002 sample results](https://www.cs.cornell.edu/home/kleinber/kdd02.html); [core.ac.uk study](https://core.ac.uk/download/267941718.pdf) (snippet)
- In a dynamic co-word network study, Kleinberg's method performed relatively better than alternatives, but "there is unfortunately no automatic method for determining its two parameters s and gamma". A simpler derivative baseline gave false detections on word pairs with large co-occurrence values. — [TrendNets, arXiv 1905.10960](https://arxiv.org/pdf/1905.10960)
- A news adaptation replaced Kleinberg's fixed p0/p1 rates with a moving average (a baseline-relative variant). — [search result, core.ac.uk](https://core.ac.uk/download/55874802.pdf) (snippet; attribution uncertain)
- Named entities with temporally correlated bursts across multilingual web news were found with a Markov-Modulated Poisson Process, which outperformed two baselines in unsupervised discovery (WSDM 2011). — [WSDM 2011 via Unpaywall](https://unpaywall.org/10.1145%2F1935826.1935870) (snippet)
- Identifying emerging trends from raw text alone is described as very difficult and is usually helped by extra structure such as citation networks. — [Early Detection of Research Trends, arXiv 1912.08928](https://arxiv.org/pdf/1912.08928) (snippet)
- Event-detection evaluation is subjective. Graded relevance labels reduce the impact of annotator subjectivity and ambiguity. — [ACL D12-1134](https://preview.aclanthology.org/fix_video/D12-1134.pdf) (snippet)

### Inferences
- The cheapest workable "new connection" definition is: the pair had at most one co-mention article in the previous N weeks (baseline) and has at least k articles from at least 2 outlets in the current window, with NPMI above a floor. A z-score over a weekly baseline breaks down for pairs with near-zero baselines (division by a tiny variance), so use a Poisson tail probability or an additive prior instead (inference, standard statistics).
- Most "rising" pairs in news will be one event that mentions both entities (a court case, a cabinet reshuffle, a deal announcement), not a lasting relationship. Burst output is best shown as "appeared together in N articles this week", never as "new relationship".
- Multi-outlet support matters more for bursts than for static edges, because one wire story syndicated across ten portals looks like a burst.

### Gaps
- No precision measurement of burst-detected entity-pair connections in news was found.
- No guidance on Kleinberg s/gamma values for daily news entity streams.

## 3. Entity linking and disambiguation: tools, LLMs, typical precision and recall

### Takeaway
On English benchmarks the best off-the-shelf linkers reach roughly 73% end-to-end F1 (ReFinED) with about 89% disambiguation accuracy once the mention is found. Their main errors are linking mentions that should be NIL, metonymy (about 30% error even for the best) and partial names (17-25%). On Indonesian news (IndEL) the available linkers do much worse: F1 0.42-0.58, recall 0.36-0.55. Acronyms and missing Indonesian labels in Wikidata are the main cause. LLM-based linking is promising but has no measured Indonesian news numbers; Indonesian LLMs show template leakage and entity hallucination.

### Cited Findings
**English, independent evaluation (unweighted average over five benchmarks):**
| System | Overall F1 | ER F1 | Disamb. acc. |
|---|---|---|---|
| ReFinED | 73.3% | 82.7% | 89.2% |
| REL | 67.7% | 82.3% | 83.0% |
| GENRE | 64.6% | 74.2% | 87.4% |
| Ambiverse | 59.0% | 76.2% | 78.3% |
| Neural EL | 50.6% | 73.6% | 68.7% |
| spaCy + prior baseline | 46.3% | 74.0% | 63.8% |
| TagMe | 43.0% | 54.2% | 80.7% |
— [A Fair and In-Depth Evaluation of Existing End-to-End EL Systems, arXiv 2305.14937](https://ar5iv.labs.arxiv.org/html/2305.14937)
- Disambiguation error rates by category, same paper: metonyms 30.8% (ReFinED), 27.1% (REL), 28.4% (GENRE); partial names 16.8% / 25.3% / 19.5%; rare entities 17.5% / 30.9% / 15.1%; demonyms 5.7% / 19.0% / 2.1%. False positives on ground-truth-NIL mentions are the largest error count for ReFinED (121.2), REL (115.4) and Ambiverse (121.8); GENRE has fewer (52.2). GENRE's precision is always above its recall. — [arXiv 2305.14937](https://ar5iv.labs.arxiv.org/html/2305.14937)
- Systems trained only on AIDA-CoNLL "perform very poorly on all other benchmarks". Ambiverse on the web-news benchmark (News-Fair) is "hardly better than the baseline". — [arXiv 2305.14937](https://ar5iv.labs.arxiv.org/html/2305.14937)
- Self-reported: ReFinED is 6x faster than the BLINK bi-encoder, which has 9 points lower average F1, and it links to Wikidata, covering 15x more entities than Wikipedia-only systems. — [ReFinED, arXiv 2207.04108](https://arxiv.org/pdf/2207.04108)
- In an out-of-domain test (operations and maintenance text, Wikidata targets), ReFinED variants were strongest, GENRE scored very low, and ReFinED's AIDA-trained model scored zero in some columns. Linker results depend heavily on domain and training configuration. — [arXiv 2507.22935](https://arxiv.org/pdf/2507.22935) (snippet)
- Falcon 2.0 is a rule-based entity and relation linker over Wikidata. — [arXiv 1912.11270](https://arxiv.org/pdf/1912.11270) (no numbers obtained)

**Indonesian (IndEL, NLDB 2024, the first Indonesian EL benchmark; general domain built from NER UI news sentences, linked to Wikidata):**
- GERBIL micro scores, general domain: Babelfy P 0.728 / R 0.372 / F1 0.492; DBpedia Spotlight 0.675 / 0.358 / 0.468; MAG 0.427 / 0.417 / 0.422; OpenTapioca 0.798 / 0.411 / 0.542; WAT 0.612 / 0.555 / 0.582 (best F1). — [IndEL paper PDF](https://papers.dice-research.org/2024/NLDB_IndEL/public.pdf) (full text read)
- Of 55 randomly sampled NIL entities in the general domain, only 14.5% exist as Wikidata entry names and only 12.7% as Indonesian labels; the main reason given is the use of acronyms. — [IndEL](https://papers.dice-research.org/2024/NLDB_IndEL/public.pdf)
- IndEL general domain: 4,765 entities after adjudication, an average of 2.4 entities per sentence, and 31% unique entities. — [IndEL](https://papers.dice-research.org/2024/NLDB_IndEL/public.pdf)
- The source NER dataset (NER UI) itself had misspelled entities, wrong spans (for example "Fakultas Ekonomi" split off from its university) and missed entities, all of which needed correction during linking. — [IndEL](https://papers.dice-research.org/2024/NLDB_IndEL/public.pdf)
- ELEVATE-ID (same group, 2026) evaluates LLMs for end-to-end Indonesian EL and reports that the Indonesian LLMs Komodo and Merak suffer from template leakage and entity hallucination respectively. — [arXiv 2510.14307](https://arxiv.org/pdf/2510.14307v1) (snippet; numbers not obtained)

**LLM-based linking:**
- EntGPT (GPT-3.5 prompting) reports state-of-the-art zero-shot EL results. — [EntGPT, arXiv 2402.06738](https://arxiv.org/html/2402.06738v3) (numbers not obtained)
- Prompting an LLM for Wikipedia URLs and resolving them to Wikidata QIDs through SPARQL: the GPT-4 variant beat conventional methods on recall and F-score on QA datasets (LC-QuAD2.0, SimpleQuestions, WebQSP), not news. — [IEEE CANDARW 2024 via Unpaywall](https://unpaywall.org/10.1109%2FCANDARW64572.2024.00030) (snippet)
- LELA (2026) claims to beat other true zero-shot methods on Wikidata-style KGs without fine-tuning. — [arXiv 2601.05192](https://arxiv.org/html/2601.05192) (self-reported, numbers not obtained)
- GPT and Llama compared with ReLiK on long-tail historical-text EL (MHERCL). — [X-TAIL 2024, CEUR Vol-3967](https://ceur-ws.org/Vol-3967/X-TAIL-2024_paper_2_short.pdf) (numbers not obtained)

### Inferences
- For this project the question is not "which linker" but "how trustworthy is the alias table". The KB already has canonical entities; linking to Wikidata QIDs adds value mainly for national-level figures and listed companies. IndEL's numbers suggest an off-the-shelf linker would miss most Indonesian mentions (recall at or below 0.55) and get roughly 1 in 4 of the ones it links wrong. A local alias table that a human has curated for the top N entities will very likely beat any linker on precision for those entities.
- The NIL problem (linking a mention that has no KB entry to the closest wrong entry) is the largest English error class and maps directly onto alias-table over-merging. A canonicaliser should prefer "new entity" over "nearest existing entity" when the match is weak.
- Metonymy ("Istana" for the presidency, "Senayan" for the DPR, "Kejagung" for the Attorney General's office) and partial names (surname-only or first-name-only mentions) are the two hardest classes in English and are likely worse in Indonesian.
- An LLM is most useful for the long-tail adjudication queue (ambiguous aliases, NIL decisions), not for bulk linking. That keeps the cost bounded.

### Gaps
- No measured precision/recall of LLM entity linking on Indonesian news was found (ELEVATE-ID numbers not retrieved).
- No numbers for spaCy's entity linker, BLINK on non-English text, OpenTapioca outside IndEL, or mGENRE on Indonesian.

## 4. Indonesian specifics: mononyms, honorifics, abbreviations, NER datasets and F1

### Takeaway
Indonesian NER is mature enough (F1 roughly 75-90 depending on dataset) that extraction is not the bottleneck. Canonicalisation is: acronyms, mononyms, honorifics and regional name variants. No sourced, measured study of mononym or honorific handling in Indonesian EL was found, so those recommendations are inferences.

### Cited Findings
- IndoNLU benchmark sizes: NERGrit has 1,672 train / 209 validation / 209 test examples; NERP has 6,720 / 840 / 840. — [IndoNLU, arXiv 2009.05387](https://arxiv.org/pdf/2009.05387) (snippet)
- IndoLEM: IndoBERT reached 74.9 entity-level F1 on NER UGM and 90.1 on NER UI test sets. — [IndoLEM, arXiv 2011.00677](https://arxiv.org/pdf/2011.00677)
- A fine-tuned Indonesian BERT on NERGrit reports P 0.772 / R 0.822 / F1 0.796 (evaluation set, single model card). — [Hugging Face AptaArkana/indonesian_bert_base_NER_indoNLU](https://huggingface.co/AptaArkana/indonesian_bert_base_NER_indoNLU)
- A study fine-tuning IndoBERT on NERGrit reports F1 83.67%, up from a 72.38% baseline. — [jurnal.unimed.ac.id](https://jurnal.unimed.ac.id/2012/index.php/cess/article/download/67219/27670/155530) (snippet)
- NusaBERT on NERP: validation F1 0.823. — [Hugging Face LazarusNLP/NusaBERT-base-NERP](https://huggingface.co/LazarusNLP/NusaBERT-base-NERP/blob/main/README.md)
- An IndoBERT-based GLiNER reached F1 76.58% on a combined corpus including NERGrit and NERP (baseline 74.70%). — [ETASR article](https://www.etasr.com/index.php/ETASR/article/download/18482/6749/93672) (snippet)
- These figures come from different splits (validation vs test) and scoring schemes (entity vs token level) and are not directly comparable. — same sources as above
- Acronyms are the main reason Indonesian NIL entities are missing from Wikidata (see section 3). Wikidata has few Indonesian labels. — [IndEL](https://papers.dice-research.org/2024/NLDB_IndEL/public.pdf)
- IndEL used 4th-year students as annotators, two per document, with a third adjudicator, after a 20-sentence trial round on NER UGM. — [IndEL](https://papers.dice-research.org/2024/NLDB_IndEL/public.pdf)

### Inferences (untested; no source found)
- **Mononyms:** "Jokowi", "Prabowo", "Gibran", "Anies", "Ganjar", "Bahlil" are unambiguous in national news, but a bare first name ("Budi", "Agus", "Sri") is highly ambiguous. A safe rule is to accept a mononym alias only when it is on a curated list or when the full name appears earlier in the same article, and otherwise to keep it unresolved.
- **Honorifics and titles:** strip prefixes before matching (Bapak/Pak, Ibu/Bu, Saudara, H./Hj. (hajj), KH, Dr./dr., Ir., Prof., Drs., S.H., M.Si., Jenderal/Jend., Kapolri, Menteri, Gubernur...). Keep the title as a role attribute, because roles help disambiguation ("Menkeu Sri" = Sri Mulyani in a given period). Academic suffixes (S.E., M.M.) appear after names and are often split by NER.
- **Role-as-name metonymy:** "Menkeu", "Kapolri", "Gubernur DKI", "Presiden" refer to different people over time. They should link to a role entity, or to a person only with a date range, never permanently.
- **Acronyms:** KPK, DPR, MPR, BI, OJK, BEI/IDX, LPS, BPK, BPKP, Kemenkeu, Kejagung, Polri and so on are mostly unambiguous nationally. Short ones collide: "BI" (Bank Indonesia vs other uses), "PT" (company prefix, not an entity), "DPRD" (needs a region to be an entity), "Polda"/"Pemkab"/"Pemprov" (generic without the region). A regional prefix or suffix ("Polda Metro Jaya", "Pemprov Jatim") must stay part of the canonical name.
- **Company names:** "PT ... Tbk" variants, ticker codes (BBCA) and brand names ("BCA") need explicit aliases. Ticker-based anchoring (as already done with listed_companies) is the highest-precision link available.
- **Regional names:** spelling variants (Jogja/Yogyakarta/DIY, Jatim/Jawa Timur), kabupaten vs kota with the same name (Kabupaten Bogor vs Kota Bogor), and old vs new province names after splits (Papua's 2022 provinces).

### Gaps
- No Indonesian study measuring mononym, honorific or acronym disambiguation accuracy was found.
- The original IndoNLU baseline F1 table for NERGrit/NERP was not retrieved.
- No measurement of LLM-extraction NER quality on Indonesian news was found.

## 5. Evaluation: how to measure linking precision and co-mention edge quality; adequate sample sizes

### Takeaway
Papers and products evaluate with hand-checked samples (micro P/R/F1 via GERBIL for EL), double annotation with adjudication, and precision@k for ranked edges. A sample of 100-200 judged items gives a ±6-8 point 95% interval on precision, which is enough to accept or reject a feature against a target such as 0.8. This project has already run a 150-item hand check with high agreement between owner and model.

### Cited Findings
- IndEL: two independent annotators per document plus a third adjudicator. Linked entities fell into Agreed / Disagreed / OneNoLink. General-domain group 1 had 1,975 Agreed, 246 Disagreed and 527 OneNoLink before the second pass; group 2 had 1,905 / 191 / 258; the specific domain 2,266 / 179 / 34. A second annotation pass and adjudication followed. Adjudication found up to 18% "invalid entities" (common nouns labelled as entities) among the disagreements in one group. — [IndEL](https://papers.dice-research.org/2024/NLDB_IndEL/public.pdf)
- EL systems are compared with micro precision, recall and F1 over all annotations using the GERBIL framework. — [IndEL](https://papers.dice-research.org/2024/NLDB_IndEL/public.pdf)
- The Fair EL evaluation separates entity recognition (ER) F1 from disambiguation accuracy and reports per-category error rates (NIL, metonym, partial name, rare, demonym). Splitting errors by type is more actionable than a single F1. — [arXiv 2305.14937](https://ar5iv.labs.arxiv.org/html/2305.14937)
- Open relation extraction authors argue that evaluating only against a database cannot determine precision for most extractions; manual or sampled annotation is needed. — [ACL W12-3004](https://preview.aclanthology.org/moar-dois/W12-3004.pdf)
- External, non-text validation of co-mention edges: news-derived country networks compared with CDS-correlation networks showed small but significant overlap. — [arXiv 1406.5323](https://arxiv.org/abs/1406.5323)
- Who You Elect notes that a hand-crafted reference network does not scale as an evaluation method. — [CEUR-WS Vol-1831 paper 3](https://ceur-ws.org/Vol-1831/paper_3.pdf)
- Local evidence (this repo, SYS-123 G2): the owner hand-checked 150 LLM-typed entity links (pilot 2). Precision was 85/150 = 0.567 (supplier_of 14/33, lender_to 17/34), recall 0.944. An independent model read agreed on 142/150 (kappa 0.89). Most errors were reversed direction and "jv_partner" used for any partnership. — commit 0b29b9d in this repository

### Inferences
- **Sample size (standard binomial arithmetic, not from a cited source):** the 95% half-width of a precision estimate is about 1.96 * sqrt(p(1-p)/n). At p = 0.8 that is ±0.078 for n = 100, ±0.055 for n = 200 and ±0.039 for n = 400. At p = 0.5 it is ±0.098 for n = 100 and ±0.05 for n = 385. For a go/no-go against a threshold (for example "precision at least 0.8"), 100-150 items stratified by entity type is adequate unless the measured value lands within about 0.07 of the threshold. The SYS-123 check (n = 150, p = 0.567, half-width about ±0.08) was decisive because it fell well below the gate.
- **Stratify:** sample by entity type (person/org/location), by frequency band (head vs tail entities, since tail entities fail more often: 15-31% rare-entity error in English) and, for edges, by score band, so precision@k can be read per band.
- **For co-mention edges, measure precision@k per anchor entity:** for 20-30 anchor entities, judge the top 10 neighbours each (200-300 judgements). Label each neighbour "real relationship", "same event only" or "noise/hub". "Same event only" is the dominant middle class in news, and it is what distinguishes a co-mention feature from a relationship feature.
- **Agreement:** with kappa 0.89 already shown between owner and model on a relation task, a model pre-label plus owner review of disagreements is a credible cheap protocol. Report kappa on a 30-50 item overlap before trusting model-only labels.
- **Alias-table precision check:** sample 100 merged alias rows (alias to canonical) weighted by mention count, and separately 50 random entities with more than 1 alias, then judge whether each merge is the same real-world entity. Over-merging (two people under one canonical) is the error that corrupts co-mention features most silently.

### Gaps
- No published standard for "adequate" sample size in news co-mention edge evaluation was found. The figures above are binomial arithmetic.
- No inter-annotator agreement figure (kappa) was found for news co-mention edge judgements in the literature. IndEL reports agreement counts, not kappa.

## 6. Cost: what needs no LLM call vs what needs one

### Takeaway
Everything statistical (counts, NPMI/LLR, support floors, disparity-filter backbone, burst/baseline detection, hub suppression, syndication dedup) is pure SQL or pandas over the existing entity_mentions table and costs no LLM calls. LLMs are needed only for typing or explaining a relationship, resolving ambiguous aliases and NIL decisions, and sentence-level evidence when mention offsets are not stored. Measured evidence here (SYS-123) shows that LLM relationship typing is the unreliable part (precision 0.567), so the cheap statistical layer should be the product and the LLM layer optional.

### Cited Findings
- The disparity filter has a closed-form per-edge p-value computed from node degree and normalised weight, with no model training needed. — [arXiv 0904.2389](https://arxiv.org/html/0904.2389v1)
- The occurrence-count null model used for streaming financial news entity networks was chosen because it is close to a configuration model and fast to compute. — [arXiv 1406.5323](https://arxiv.org/abs/1406.5323)
- NPMI filtering of sentence co-mentions (drop NPMI < 0) needs only counts. — [SoftNER, arXiv 2101.05961](https://arxiv.org/pdf/2101.05961)
- LLM relationship typing on this project's entities: precision 0.567 on 150 owner-checked links, with errors dominated by reversed direction and over-broad type use. — commit 0b29b9d in this repository
- Context-aware co-mention scoring (CoCoScore) is a learned but small model trained by distant supervision, an intermediate between pure counting and LLM calls. — [CoCoScore, bioRxiv](https://www.biorxiv.org/content/10.1101/444398v1.full.pdf)

### Inferences
- **No-LLM tier (SQL/statistics):**
  - per-entity mention counts and trends;
  - co-mention counts over distinct articles and outlets, after syndication dedup by title or URL similarity;
  - NPMI, LLR and lift with a support floor, plus disparity-filter alpha;
  - "appeared together this week" burst lists against a 4-8 week baseline;
  - hub and generic-entity suppression lists;
  - alias-table QA queries (aliases mapped to more than one canonical entity, canonical entities with mentions in disjoint contexts);
  - the "Terkait" (related articles) feature, driven by shared rare entities.
- **Cheap embedding tier (no LLM, local compute):** use the existing L1/L2 embeddings to check that the co-mention articles of a pair are one event cluster (so the pair is "same event only") or several distinct clusters (a recurring relationship). The newsletter's clustering code already does similar work.
- **LLM tier:** typing or naming a relationship, writing a one-line "why connected" explanation from co-mention sentences, and adjudicating ambiguous aliases and NIL cases in a small queue. Costs scale with the number of reviewed pairs, not with corpus size, if only top-ranked pairs are sent.
- A useful principle from these findings: show the statistics ("co-mentioned in 7 articles from 4 outlets this month, 5 times the usual rate") rather than an asserted relation type. That keeps every claim checkable and avoids the reversed-direction and over-typing errors measured in SYS-123.

### Gaps
- No published cost comparison of statistical vs LLM-based relationship extraction on news was found.
- Token cost per adjudicated alias or pair for the project's DeepSeek/SumoPod setup was not measured in this research. It would come from api_usage_log.

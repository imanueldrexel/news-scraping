# Embedding models (2024-2026) for event-level similarity in Indonesian news

Research date: 2026-11-24. Scope: choosing an encoder to cluster one entity's Indonesian articles into distinct events. The hard case is two different events about the same entity. Production today: `paraphrase-multilingual-MiniLM-L12-v2` (384-d, 128-token window, first two paragraphs = NEWS_L1) and `intfloat/multilingual-e5-large` (1024-d, loaded for the importance probe). Hardware: Windows CPU, Python 3.9, ~3k articles/day, ~250k one-off backfill.

Provenance labels used below: **[self]** = numbers reported by the model's own authors; **[3rd]** = independent benchmark; **[in-house]** = measured in this repo (EXPERIMENTS.md).

## 1. Candidates: what exists and what Indonesian-specific benchmarks say

### Takeaway
The only large independent benchmark with an Indonesian breakdown is SEA-BED (ACL 2026; 70 Indonesian datasets). On it, the top general-purpose models are within about 1 point of each other on Indonesian (~79.5-80.5). multilingual-e5-large-instruct is at the top of the practical (≤0.6B, CPU-feasible) tier, and plain multilingual-e5-large is close behind. The production MiniLM is last among the dedicated embedders (71.48). Qwen3-Embedding-0.6B does well on MMTEB (self-reported) but drops sharply on SEA-BED.

### Cited Findings
**SEA-BED (Southeast Asian embedding benchmark) [3rd]**
- It has 169 datasets, 9 tasks and 10 languages, and about 71% of the datasets are human-made rather than machine-translated. Indonesian is one of the 10 languages. Published at ACL 2026 (arXiv 2508.12243, first posted Aug 2025). — [SEA-BED arXiv](https://arxiv.org/html/2508.12243v2); [ACL Anthology](https://aclanthology.org/2026.acl-long.397/)
- Indonesian per-language average (Table 6, 70 Indonesian datasets):

  | Model | ind |
  |---|---|
  | GritLM-7B | 80.47 |
  | bge-multilingual-gemma2 | 79.93 |
  | Qwen3-Embedding-8B | 79.73 |
  | Cohere embed-multilingual-v3.0 | 79.72 |
  | multilingual-e5-large-instruct | 79.50 |
  | multilingual-e5-large | 78.59 |
  | bge-m3 | 78.09 |
  | jina-embeddings-v3 | 77.35 |
  | Qwen3-Embedding-0.6B | 75.60 |
  | paraphrase-multilingual-mpnet-base | 74.60 |
  | LaBSE | 73.98 |
  | paraphrase-multilingual-MiniLM-L12 | 71.48 |

  — [SEA-BED](https://arxiv.org/html/2508.12243v2)
- On human-made Indonesian datasets only: Qwen3-8B 82.98, bge-multilingual-gemma2 83.28, mE5-large-instruct 82.06, mE5-large 81.90, bge-m3 81.28. — [SEA-BED](https://arxiv.org/html/2508.12243v2)
- Ranking shift against MMTEB: Qwen3-Embedding-0.6B falls from 2nd to 8th on SEA-BED, and Qwen3-8B from 1st to 2nd. mE5-large-instruct, bge-multilingual-gemma2 and mE5-large rise significantly. — [SEA-BED](https://arxiv.org/html/2508.12243v2)
- mE5-large-instruct gives very high cross-dialect similarity for Indonesian-Malay (0.9682). MiniLM-L12-v2 is weak on Indonesian-Filipino (0.4601). — [SEA-BED](https://arxiv.org/html/2508.12243v2)

**SEA-Embedding paper (arXiv 2606.03027, 2 Jun 2026; AI Singapore; reuses SEA-BED) [3rd for baselines, self for its own models]**
- Indonesian scores: embeddinggemma-300m 0.802, multilingual-e5-large-instruct 0.795, Qwen3-Embedding-0.6B 0.756, Qwen3-Embedding-8B 0.797, bge-m3 (dense) 0.781, jina-embeddings-v5 0.764, harrier-oss-v1-0.6b 0.809, SEA-Embedding-E5-Large-600M 0.808, SEA-Embedding-ModernBERT-300M 0.787. — [SEA-Embedding](https://arxiv.org/html/2606.03027v1)
- SEA-Embedding-E5-Large-600M is built on E5-Large with a 512-token maximum. The models sit in the HF collection `aisingapore/sea-lion-modernbert-and-embedding`. The page states no model license. — [SEA-Embedding](https://arxiv.org/html/2606.03027v1)

**LazarusNLP Indonesian sentence-embedding benchmark (GitHub; undated) [3rd]**
- STS-B Indonesian (machine-translated), Spearman: paraphrase-multilingual-mpnet-base-v2 83.83 (best), ConGen-SimCSE-IndoBERT 81.16, ConGen-Indo-e5-small 80.94, mE5-base 79.72, mE5-large 79.44, all-NusaBERT-Large-v4 79.23, mE5-small 78.89. — [LazarusNLP](https://github.com/LazarusNLP/indonesian-sentence-embeddings)
- MIRACL-id retrieval, nDCG@10: mE5-large 76.16, mE5-base 75.16, mE5-small 74.80, all-Indo-e5-small-v4 73.23, all-NusaBERT-Large-v4 71.99, mpnet-base-v2 57.97. — [LazarusNLP](https://github.com/LazarusNLP/indonesian-sentence-embeddings)
- IndoNLI pair classification, AP lay/expert: mE5 models are weak (mE5-large 61.39/51.62). NusaBERT-Large-v4 scores 73.26/61.14 and all-Indo-e5-small-v2 76.29/57.05. — [LazarusNLP](https://github.com/LazarusNLP/indonesian-sentence-embeddings)
- MASSIVE-id classification accuracy: mE5-large is best (intent 70.04, scenario 74.11). — [LazarusNLP](https://github.com/LazarusNLP/indonesian-sentence-embeddings)
- LaBSE, MiniLM-L12-v2, bge-m3 and the newer models are not in this benchmark. — [LazarusNLP](https://github.com/LazarusNLP/indonesian-sentence-embeddings)

**MMTEB / MTEB(Multilingual) [self, from Qwen's model card, competitor numbers taken from the leaderboard on 2025-05-24]**

| Model | Size | Clustering | PairClass | Retrieval | STS |
|---|---|---|---|---|---|
| multilingual-e5-large-instruct | 0.6B | 50.75 | 80.86 | 57.12 | 76.81 |
| BGE-M3 | 0.6B | 40.88 | 80.76 | 54.60 | 74.12 |
| Qwen3-Embedding-0.6B | 0.6B | 52.33 | 80.83 | 64.64 | 76.17 |
| Qwen3-Embedding-4B | 4B | 57.15 | 85.05 | 69.60 | 80.86 |
| Qwen3-Embedding-8B | 8B | 57.65 | 86.40 | 70.88 | 81.08 |
| Gemini Embedding (API) | – | 54.59 | 83.63 | 67.71 | 79.40 |

— [Qwen3-Embedding-0.6B model card](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B); [Qwen3 Embedding paper, arXiv 2506.05176 (Jun 2025)](https://arxiv.org/html/2506.05176v3)
- The MMTEB paper (ICLR 2025, arXiv 2502.13595) defines MTEB(Multilingual), (Europe) and (Indic). I did not confirm a dedicated Indonesian split in it. — [MMTEB](https://arxiv.org/pdf/2502.13595)
- EmbeddingGemma-300M [self]: 768-d with MRL down to 512/256/128. MTEB(Multilingual, v2) mean task score is 61.15 at 768-d and 58.23 at 128-d. Q8_0 scores 60.93 and Q4_0 60.62. Activations do not support float16 (use fp32 or bf16). — [EmbeddingGemma model card](https://ai.google.dev/gemma/docs/embeddinggemma/model_card?hl=en)

### Inferences
- For Indonesian specifically, the independent evidence ranks mE5-large-instruct ≈ mE5-large ≈ bge-m3 well above MiniLM (about +7 to +8 points on SEA-BED ind). Replacing MiniLM for event clustering is supported by the evidence. Choosing among the top ~0.6B models is not, because they are within about 1.5 points.
- Qwen3-Embedding-0.6B's MMTEB lead (self-reported) does not carry over to SEA-BED. Do not choose it on leaderboard grounds.
- Some Indonesian-specific models (NusaBERT/Indo-e5 SimCSE-style) beat mE5 on IndoNLI pair classification, but lose on retrieval and are older and smaller. No evidence shows them better at event-level similarity.

### Gaps
- I found no Indonesian-only clustering or STS breakdown on SEA-BED. Its task-type tables average over all 10 languages.
- I found no third-party Indonesian numbers for gte-multilingual-base, snowflake-arctic-embed-l-v2.0, nomic-embed-text-v2-moe or LaBSE beyond SEA-BED's LaBSE row.
- "harrier-oss-v1" appears only in the SEA-Embedding table. I did not verify who published it.
- I did not reach a live MTEB leaderboard filtered to `ind`. The leaderboard is dynamic and could not be fetched.

## 2. Clustering-specific scores (multilingual and SEA)

### Takeaway
On clustering, multilingual-e5-large-instruct is the best ≤0.6B model in both an independent SEA benchmark (0.581) and the self-reported MMTEB table (50.75, behind only Qwen3-0.6B at 52.33). bge-m3 dense is consistently weak at clustering (40.9-42.2), even though it is strong on retrieval and pair classification. EmbeddingGemma-300M scores high on Indonesian overall but low on clustering (0.402).

### Cited Findings
- SEA-BED task-type averages (all languages): mE5-large-instruct is first on clustering at 58.09 (pair classification 66.58, STS 75.59). Qwen3-8B 52.93, jina-v3 50.90, bge-multilingual-gemma2 49.14, mE5-large 47.83, bge-m3 42.23, LaBSE 41.39. — [SEA-BED](https://arxiv.org/html/2508.12243v2)
- SEA-Embedding Table 7 clustering: mE5-large-instruct 0.581, SEA-Embedding-E5-Large 0.540, Qwen3-8B 0.529, SEA-Embedding-ModernBERT 0.493, harrier-0.6b 0.454, Qwen3-0.6B 0.439, bge-m3 0.422, embeddinggemma-300m 0.402. — [SEA-Embedding](https://arxiv.org/html/2606.03027v1)
- MMTEB clustering [self via Qwen card]: Qwen3-0.6B 52.33, mE5-large-instruct 50.75, BGE-M3 40.88. — [Qwen3-Embedding-0.6B card](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B)

### Inferences
- MTEB/SEA clustering tasks are topic clustering (e.g. by category), not event clustering. They measure the wrong granularity for our hard case. A high topic-clustering score may even mean that same-topic, different-event articles are pulled together *more* strongly. Treat these numbers as a quality floor, not as evidence for event separation.
- The instruct variant's clustering lead over plain mE5-large (58.09 vs 47.83 on SEA-BED) is large. It is the clearest evidence that a task instruction changes the clustering geometry of this model family.

### Gaps
- I found no benchmark of event-granularity clustering for Indonesian.

## 3. Event-level vs topic-level similarity: evidence

### Takeaway
No 2024-2026 study benchmarks these encoders on "same entity, different event". The closest evidence is mixed. A 2025 Slovene story-identification study found bge-m3 dense best (AMI 0.838 vs TF-IDF 0.603), and found that named entities help mostly with *outliers*, not overall clustering. In SemEval-2022 Task 8 (no Indonesian), off-the-shelf embeddings reached 0.759 against 0.818 for the best fine-tuned system, and embedding several fields (title + body + date) mattered. Older work (2021) shows off-the-shelf BERT merges topically related but distinct events unless it is fine-tuned with triplet loss or made entity-aware.

### Cited Findings
**Real-time News Story Identification (arXiv 2508.08272, Aug 2025; Slovene)**
- Evaluation set: 6,400 articles, 4,028 stories.
- Encoders: TF-IDF, distiluse-base-multilingual-cased-v2, paraphrase-MiniLM-L6-v2, TSDAE, DistilBERT, BGE-M3. BGE-M3 was selected.
- k-means AMI / silhouette / outlier CA:
  - BGE-M3 text-only: 0.838 / 0.445 / 0.720
  - entities-only: 0.678 / 0.273 / 0.762
  - text+entities: 0.791 / 0.375 / 0.768
  - TF-IDF: 0.603 / 0.204 / 0.724
- It notes that two football matches with similar text get embedded as similar despite being different events.
- Fixes: NER concatenation, outlier detection by entities, a 10-day window with a fading factor, and merging clusters by entity-derived topic terms. Online DBSTREAM went from 0.162 to 0.569 AMI after merging.
- Summarising articles before embedding *lowered* AMI (0.838 → 0.780).

— [arXiv 2508.08272](https://arxiv.org/html/2508.08272v1)

**SemEval-2022 Task 8, multilingual news article similarity**
- ~10k pairs, 18 language pairs, 10 languages. Indonesian is not among them (en, es, ru, de, fr, ar, it, tr, pl, zh).
- Motivation: "two articles may have substantial textual overlap but describe similar events that happened years apart."
- Best Pearson 0.818 (XLM-R based, fine-tuned). Pretrained embeddings *without fine-tuning* reached 0.759. A two-feature regressor (shared named entities + embedding cosine) reached 0.677.
- "Systems that used multiple parts of the article (headline, body, publication date) and systems that fine-tuned ... embeddings generally performed better."
- Baselines found the Jaccard overlap of named entities and of text correlated with "Very Similar". One annotated example shared GEO, ENT and TIME "but still refer to different events."

— [SemEval-2022 Task 8 overview](https://aclanthology.org/2022.semeval-1.155/)

**Other work**
- Event-driven news stream clustering (EACL 2021): without fine-tuning, BERT "cannot separate events at the desired granularity" (e.g. two different soccer events). Triplet-loss fine-tuning plus entity-aware representations significantly improve clustering. — [EACL 2021](https://aclanthology.org/2021.eacl-main.198.pdf)
- Time-aware document embeddings for TDT (arXiv 2112.06166): fusing timestamps with text helps, because same-event stories are written close in time. — [arXiv 2112.06166](https://arxiv.org/pdf/2112.06166)
- Instruction-conditioned embeddings: GSTransform (ACL 2025) shows that instructions reorganise similarity so that clusters emphasise the aspect asked for (e.g. intent). It evaluates on multi-aspect sets, not news events. — [arXiv 2505.24754](https://arxiv.org/pdf/2505.24754)
- AspectCSE shows aspect-specific embeddings of the same texts distribute differently. — [arXiv 2307.07851](https://arxiv.org/pdf/2307.07851)

**Instructions in the candidate models [self]**
- Qwen3-Embedding: queries use `Instruct: {task}\nQuery:{text}`; documents need no instruction. Omitting the instruction drops retrieval by about 1-5%. Write instructions in English even for multilingual data. — [Qwen3-Embedding-0.6B card](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B)
- multilingual-e5-large-instruct: same `Instruct: ...\nQuery: ...` template, no instruction on documents. Leaving it out degrades performance "because this is how the model is trained." — [mE5-large-instruct card](https://huggingface.co/intfloat/multilingual-e5-large-instruct); [mE5 report arXiv 2402.05672 (2024)](https://huggingface.co/intfloat/multilingual-e5-large-instruct)
- bge-m3 "no longer requires adding instructions." — [bge-m3 card](https://huggingface.co/BAAI/bge-m3)

### Inferences
- Off-the-shelf dense embeddings capture "same story" fairly well (0.76 Pearson in SemEval; AMI 0.84 in the Slovene study). The residual errors are exactly our hard case: same topic and entities, different event.
- The literature's remedies are features outside the encoder, not a better encoder:
  - a time window or decay,
  - entity and number overlap as an outlier check,
  - multi-field input (headline + lead + date),
  - fine-tuning on same/different-event pairs.
- For symmetric clustering with an instruct model, put the same instruction on *both* sides (every article is a "query"). Untested on this corpus. Example: `Instruct: Identify the specific news event (what happened, when, to whom) reported in this Indonesian article\nQuery: {title}\n{lead}`.
- Whether an event instruction separates same-entity events better than a topic instruction is unproven. GSTransform/AspectCSE suggest the effect exists. It must be measured on our own pairs.
- Summarising before embedding hurt in the Slovene study. Prefer raw headline + lead, not LLM summaries.

### Gaps
- I found no study comparing mE5-instruct, Qwen3, bge-m3 or EmbeddingGemma on same-entity different-event pairs, in any language.
- I found no evidence on event-level similarity for Indonesian.
- The Springer 2026 "Event-based news embedding: leveraging entities, themes, and historical context" paper (Neural Computing & Applications) is paywalled. I could not read its results. — [Springer](https://link.springer.com/article/10.1007/s00521-026-12021-2)
- I did not find e5's official clustering instruction strings. The model card points to `unilm/e5/utils.py`, which I did not fetch.

## 4. Sequence length, dimension, CPU throughput, memory, feasibility

### Takeaway
On this machine, measured in-house, e5-large costs ~0.29 s/article batched (~0.35 s one at a time) at a ~200-word input, with ~3.9 GB RSS. That makes 3k/day ≈ 15 min and a 250k backfill ≈ 20 h of CPU, feasible as an overnight-plus job. The 0.6B-class models (bge-m3, Qwen3-0.6B, mE5-large-instruct) are in the same cost class. 4B/8B models are not practical on CPU for the backfill.

### Cited Findings
| Model | Params | Max tokens | Dims | Source |
|---|---|---|---|---|
| paraphrase-multilingual-MiniLM-L12-v2 | — | 128 (as used here) | 384 | in-house (CLAUDE.md / SYS-109) |
| multilingual-e5-large(-instruct) | 24 layers ("0.6B" in Qwen table) | 512 | 1024 | [mE5-instruct card](https://huggingface.co/intfloat/multilingual-e5-large-instruct) |
| bge-m3 | ~0.6B | 8192 | 1024 dense + sparse + ColBERT | [bge-m3 card](https://huggingface.co/BAAI/bge-m3) |
| Qwen3-Embedding-0.6B / 4B / 8B | 0.6B / 4B / 8B | 32K | up to 1024 (0.6B), MRL 32-1024 | [Qwen3 card](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B) |
| EmbeddingGemma | 300M | — | 768 (MRL 512/256/128) | [EmbeddingGemma card](https://ai.google.dev/gemma/docs/embeddinggemma/model_card?hl=en) |
| jina-embeddings-v3 | 570M | 8192 | — | [jina v3 paper](https://arxiv.org/html/2409.10173v3) |
| gte-multilingual-base (mGTE) | 305M | 8192 (third-party listing) | 768 | [mGTE paper](https://arxiv.org/html/2407.19669v1); [Nomic v2 paper table](https://arxiv.org/html/2502.07972v3) |
| snowflake-arctic-embed-l-v2.0 | 303M (Arctic paper) vs 568M (Nomic paper) | ~8k (secondary source only) | 1024, truncatable to 256 | [Arctic-Embed 2.0](https://arxiv.org/html/2412.04506v2) |
| nomic-embed-text-v2-moe | 305M | trained at 2,048 | — | [Nomic v2](https://arxiv.org/html/2502.07972v3) |
| SEA-Embedding-E5-Large-600M | 600M | 512 | — | [SEA-Embedding](https://arxiv.org/html/2606.03027v1) |

**In-house measurements [in-house]**
- e5-large scoring 100 real articles: 353 ms/article one at a time, 290 ms batched. Process RSS 3.9 GB with e5-large loaded. ~30 min of filter time per 5,000 articles. — EXPERIMENTS.md (SYS-37 runtime-cost entry)
- e5-large is "2.2 GB / ~10 min per 3.8k texts on CPU". — EXPERIMENTS.md (SYS-37 input-lever conclusion)
- Tokenisation of Indonesian: ~1.53 XLM-R tokens per word. 128 tokens hold a median of ~83 words. — EXPERIMENTS.md (SYS-109 entry)
- MiniLM L2 re-chunk of 100,466 articles ran at ~7 articles/s, but that includes DB writes and ~7 chunks/article. — EXPERIMENTS.md (SYS-109 production run)

**Third-party CPU numbers**
- A GitHub PR's CPU benchmark measured per-query p50 of ~178 ms for BGE-M3 and ~268 ms for Qwen3-Embedding-0.6B, with peak RSS ~2.5 GB and ~3.9 GB. These are short queries, and whether ONNX was used is unclear. — [SchemaRouter PR #1395](https://github.com/JDeun/SchemaRouter/pull/1395)

### Inferences
- **Daily load:** 3k × 0.29 s ≈ 15 min per night at e5-large's current input length (title + 500 chars, ≤200 words). At a full 512-token input (~330 words), expect roughly 1.5-2× that (≈25-30 min). This is not measured; attention cost grows with length.
- **Backfill:** 250k × 0.29 s ≈ 20 h at the current input length, or ~30-40 h at 512 tokens. Feasible across two or three nights. Run it outside the crawl window: the FAISS run lock and the 3.9 GB RSS stack with MiniLM and the FAISS indexes.
- **Reuse:** the probe already embeds `build_check_text(title, body)` with e5-large on every saved article. If that vector were persisted, it would come at zero extra encode cost. The catch: the probe uses `query:`/plain input, not an event instruction, and changing its input would invalidate the probe artifact (SYS-61 revision guard).
- **Larger models:** Qwen3-4B/8B are roughly 7-13× the parameters, implying multi-week CPU backfills. Exclude them unless a GPU appears.
- **Smaller models:** EmbeddingGemma-300M or mE5-base would be about 2× cheaper, but have weaker clustering scores (0.402 for Gemma).

### Gaps
- I found no measured CPU articles/s for mE5-large-instruct, Qwen3-0.6B, bge-m3 or EmbeddingGemma at 512 tokens on comparable hardware. A 100-article timing run on this machine is needed.
- I found no primary-source max length for arctic-embed-l-v2.0 or nomic-v2. Parameter counts for arctic conflict between sources (303M vs 568M), probably whether embedding parameters are counted.

## 5. Sparse and lexical alternatives, hybrid evidence

### Takeaway
In the one recent news-story study, TF-IDF lost clearly to dense (AMI 0.603 vs 0.838). But lexical and entity overlap remained a useful *secondary* signal for separating different events and detecting outliers, both in that study and in SemEval-2022. bge-m3 provides sparse lexical weights at no extra encode cost. No source quantifies a hybrid gain for event clustering.

### Cited Findings
- **TF-IDF vs dense:** TF-IDF k-means AMI 0.603 vs BGE-M3 dense 0.838. Entities alone beat text on outlier detection (0.762 vs 0.720 CA). — [arXiv 2508.08272](https://arxiv.org/html/2508.08272v1)
- **SemEval-2022 Task 8:**
  - Baselines found named-entity Jaccard and text Jaccard correlate with "Very Similar".
  - An SVC on these overlaps was the best baseline.
  - A regressor over shared named entities plus embedding cosine reached 0.677.
  - — [SemEval-2022 Task 8](https://aclanthology.org/2022.semeval-1.155/)
- **bge-m3 outputs:**
  - Dense, sparse `lexical_weights` (a BM25-like per-token weight, "without any additional cost") and ColBERT multi-vectors.
  - The hybrid score is w0·dense + w1·sparse + w2·colbert, with the example weights [0.4, 0.2, 0.4].
  - The card's text gives no quantified hybrid gain; the MIRACL/MLDR tables are images.
  - — [bge-m3 card](https://huggingface.co/BAAI/bge-m3); [bge-m3 paper arXiv 2402.03216 (Feb 2024)](https://huggingface.co/BAAI/bge-m3)

### Inferences
- The hard case usually differs in *specifics*: dates, amounts, counterparties, places, verbs ("akuisisi" vs "rights issue"). Lexical and number overlap on those tokens is the cheap discriminator. A dense vector of the shared entity name plus the shared topic will tend to dominate.
- A practical hybrid: dense cosine (event-instructed mE5) as the clustering metric, plus a veto or penalty when the articles' extracted numbers, dates or non-anchor entities (already in `entity_mentions`) disagree, plus a time-gap decay. This matches the Slovene pipeline (entities for outliers, a 10-day window) and SemEval's feature findings.
- bge-m3 sparse is worth a try only if bge-m3 is adopted anyway. It is weak at clustering on both benchmarks (40.9 / 42.2). Postgres FTS or TF-IDF over the entity's own articles gives the lexical signal without a new model.

### Gaps
- I found no published numbers on dense + sparse hybrids for event clustering, as opposed to retrieval.

## 6. Recommendation and a cheap in-house test

### Takeaway
Make **multilingual-e5-large-instruct** the primary candidate. It ranks first among CPU-feasible models on independent SEA clustering, it is within ~1 point of the best on Indonesian, it uses the same XLM-R tokenizer and 512-token budget as the e5-large already deployed, and it takes instructions. Run it against plain e5-large (free, already loaded), bge-m3 (dense, plus sparse as a hybrid arm) and the MiniLM L1 baseline, with an event instruction applied symmetrically. Keep MiniLM L1 vectors for now; they also serve the newsletter, RAG and arcs. Decide on in-house silver pairs, not on leaderboards.

### Cited Findings
- mE5-large-instruct: SEA-BED clustering 58.09 (first), Indonesian 79.50. Plain mE5-large: 47.83 / 78.59. MiniLM-L12: Indonesian 71.48. — [SEA-BED](https://arxiv.org/html/2508.12243v2)
- Qwen3-0.6B drops from 2nd to 8th on SEA-BED compared with MMTEB. Its SEA clustering is 0.439. — [SEA-BED](https://arxiv.org/html/2508.12243v2); [SEA-Embedding](https://arxiv.org/html/2606.03027v1)
- Both mE5-instruct and Qwen3 are trained with `Instruct: …\nQuery: …`. — [mE5-instruct card](https://huggingface.co/intfloat/multilingual-e5-large-instruct); [Qwen3 card](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B)
- Headline + body + date as inputs improved SemEval systems. Summaries hurt clustering in the Slovene study. — [SemEval-2022 Task 8](https://aclanthology.org/2022.semeval-1.155/); [arXiv 2508.08272](https://arxiv.org/html/2508.08272v1)

### Inferences (proposed protocol; not yet run)
1. **Silver pairs (no hand labels, per ADR-035).** Within one entity's articles over 90 days, take:
   - **Positives:** the same event reported by two outlets within 48 h, with high title token overlap and matching extracted numbers or dates.
   - **Hard negatives:** the same entity and same `articles.topic`, published ≥14 days apart, with disjoint numbers/dates and low title overlap. For example, two separate quarterly-results stories for one ticker, or two different KPK cases against one person.
   - Confirm a sample of each with the OPS-53 judge panel (same event? yes/no), and report the Wilson bound of the silver labels' precision.
   - Aim for ~300 positives and ~300 hard negatives across ~30 entities. Draw dev and test from different entities.
2. **Arms:**
   - (a) MiniLM, current L1 (first two paragraphs, 128 tokens).
   - (b) e5-large, `query: ` + title + lead.
   - (c) mE5-large-instruct, no instruction.
   - (d) mE5-large-instruct with an event instruction on both sides.
   - (e) the same with a topic instruction, as a control that should do *worse* on the hard negatives.
   - (f) bge-m3 dense.
   - (g) bge-m3 dense + sparse, w = 0.7/0.3.
   - (h) the best dense arm + an entity/number-mismatch penalty + a time decay.
   - Optional: (i) Qwen3-0.6B with the event instruction, (j) SEA-Embedding-E5-Large.
3. **Metrics:**
   - Hard-negative AUC (positives vs same-entity hard negatives).
   - Precision at the threshold giving 0.9 recall.
   - On ~30 entity timelines clustered by average linkage (as SYS-40 does), AMI/ARI against judge-panel event labels.
   - Measure s/article for each arm on 100 articles on this machine.
4. **Cost of the test:** encoding ~5k articles × 6 arms at ~0.3 s ≈ 2.5 h CPU. One evening.
5. **Decision rule:** adopt the instruct model only if it beats MiniLM L1 *and* plain e5-large on hard-negative AUC by more than the dev-set CI. If the gain comes mostly from arm (h)'s non-encoder features, keep the cheaper encoder and invest in the features.
6. **MiniLM L1:** keep it. It is used by the newsletter clustering, the NEWS_L1 arcs (ADR-016) and RAG, and is pinned by `encoder.json` (SYS-61). Add the event vectors as a separate store or column keyed by `sitemap_id`, not a replacement of NEWS_L1.

### Gaps
- Every recommendation for an event-level advantage above is an inference. No source measured instruction prompts or these encoders on same-entity, different-event Indonesian pairs. The in-house test is the only way to settle it.
- The licence of the SEA-Embedding models was not checked.

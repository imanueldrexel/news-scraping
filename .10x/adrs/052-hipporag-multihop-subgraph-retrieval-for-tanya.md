# ADR-052: Trigger-gated HippoRAG sparse-PPR subgraph retrieval upgrades multi-hop /tanya Q&A within +60 MB web RAM and $0/day extra LLM spend

**Status:** proposed (2026-12-19) · **Deciders:** owner, architect, PM · **Tracker:** #708 · **Tickets:** SYS-339 #705 · **Related:** ADR-005, ADR-009, ADR-035, ADR-040, ADR-041 (`SYS-320` #680), ADR-042

## Context

Our `/tanya` RAG endpoint answers single-hop factual questions cleanly through Qdrant dense + Postgres FTS hybrid search (ADR-005, ADR-040), but it fails on multi-hop Indonesian ownership, policy, and saga questions where the bridge entity never appears in the user's question (for example, *"Which listed bank is indirectly controlled by Danantara through state banks?"* or *"How is a KPK land-bribery case connected to Bakrie property issuers?"*). Full GraphRAG or Neo4j deployments would blow past our single `31.37 GB` host's RAM ceiling and explode LLM spend. Think of it like adding a slim, laminated subway transit map to the inside cover of a dictionary: when someone looks up one word (single-hop), they don't touch the map at all (`0 ms` overhead); when they ask how to get from Station A to Station C, a 10-step finger trace on the tiny map points them straight to the exact transfer station (`bridge chunk`) in milliseconds.

Verified baseline measurements on `newsaggregator` at `HEAD 78a2ccf` / `51df3f5` (read-only audit; logged in `EXPERIMENTS.md` `2026-12-19`):
- **Web process memory & schedule headroom (ADR-040):** Post-Qdrant cutover, the live web process sits at **`2.43 GB` commit** with **`13.12 GB` free of `31.37 GB` RAM**; no Neo4j daemon, no new resident transformer encoder, and no Qdrant collection re-indexing are acceptable, and nightly `.npz` builds slot sequentially inside **`22:20–01:00` WIB** (after the `21:00→22:16` extraction/comentions/timeline run).
- **Existing clean graph & vector substrate:** `entities` = `445,672` (`ORGANIZATION` `175,419`, `PERSON` `145,334`, `LOCATION` `124,918`), `entity_comentions` = `683,277`, `entity_relations` = `6,863` KSEI rows (`5,641`-node sparse matrix solves in `0.02 s`), Qdrant `news_l1` = `389,493` / `news_l2` = `2,792,178` unit-normalized `384-d` vectors, and `scipy 1.13.1` is already installed.
- **Single-hop latency & quality bar (ADR-040):** Warm hybrid retrieval targets p95 `< 450–500 ms`; upgrading multi-hop recall must preserve `>= 0.98` top-5 overlap on existing single-hop queries with zero extra latency on the fast path.

## Decision

1. **Nightly compact sparse graph artifact (`scripts/build_hippo_graph.py`, `SYS-339` #705).**
   - Build a single compact `scipy.sparse` CSR matrix + entity/article index file `data/hippo_graph.npz` (`< 45 MB` on disk) nightly inside `22:20–01:00` WIB from `SYS-320`-cleaned `entities` (`CLEAN_ENTITY_TYPES = ('PERSON', 'ORGANIZATION')`), non-custodian KSEI `entity_relations` (plus `W_eff` weights from ADR-042), and filtered `entity_comentions` (`npmi >= 0.2`, `n_art >= 3`).
   - Store node specificity weights (`1 / log(1 + degree)`) inside `hippo_graph.npz` so star-hubs (`Prabowo`, `BEI`, `OJK`, `KPK`) cannot hijack Personalized PageRank walks.
   - Require **zero Neo4j**, **zero Qdrant re-indexing**, and **zero extra LLM calls** during nightly build (`< 30 s`, `< 350 MB` transient batch RSS).
2. **Trigger-gated HippoRAG subgraph retriever in `web/query_processor.py` (`SYS-339` #705).**
   - Lazy-load `data/hippo_graph.npz` on first multi-hop request, bounding steady-state web RAM delta strictly to **`<= +60 MB` RSS**.
   - **Zero-overhead single-hop trigger gate:** Inspect query entities and Indonesian multi-hop relation cues (`terkait`, `afiliasi`, `pengendali`, `anak usaha`, `grup`, `hubungan`, `dampak ke`, `pemegang saham`, or `>= 2` resolved canonical entities). Single-hop queries bypass HippoRAG completely (**`0 ms` overhead**, `>= 0.98` top-5 overlap with baseline Qdrant+FTS).
   - **10-step node-specificity PPR + bridge chunk verification:** On triggered multi-hop queries:
     1. Seed a personalized vector over query-matched canonical entity IDs and run `10` sparse power-iteration PPR steps (`scipy.sparse`, `< 15 ms`) damped by node specificity;
     2. Select top-K bridge entities and fetch their connecting canonical `sitemap_id` chunks from Postgres/Qdrant;
     3. **Bridge chunk cosine verification (`>= 0.45`):** Keep only bridge chunks whose query-vector cosine similarity against existing `news_l2`/`news_l1` vectors is `>= 0.45` so off-topic co-mention bridges never pollute the prompt context;
     4. Merge verified bridge chunks with baseline hybrid candidates via deterministic Reciprocal Rank Fusion (`RRF`).
3. **Deterministic non-LLM graph path block in `web/answer.py` & scripted multi-hop benchmark (`scripts/build_multihop_eval.py`).**
   - Render verified 1-to-2-hop KSEI/co-mention path evidence (e.g., `Danantara AM -> BMRI (26.65%) + BBNI (13.84%) + BBRI (8.05%) -> BRIS (48.54% indirect)`) as a deterministic, structured citation block alongside the `/tanya` answer at **`$0.00/day` extra LLM calls** (zero LLM query decomposition, zero LLM path narration).
   - Provide deterministic generator `scripts/build_multihop_eval.py` that constructs `data/eval/multihop_40.json` directly from verified multi-hop KSEI ownership chains (`W_eff` / 2-hop `entity_relations`) joined to `entity_events` / `event_members` (frozen seed, reproducible, **zero owner hand-labelling**).

## Pre-registered gates (ADR-035)

| Gate ID | Metric | Pass Bar | Sample / Method | Cost | Rollback / Off-switch Trigger |
|---|---|---|---|---|---|
| **G52-1 (Multi-hop recall)** | `Recall@5` gain on multi-hop Q&A | `>= +25 pp` `Recall@5` improvement over baseline Qdrant+FTS on scripted 40-question `data/eval/multihop_40.json` (generated by `scripts/build_multihop_eval.py` from verified KSEI chains + `entity_events`, zero owner hand-labelling) | `scripts/build_multihop_eval.py` + `scripts/eval_hipporag_tanya.py` (`SYS-339`), logged in `EXPERIMENTS.md` | `$0` (retrieval eval) | Disable `HIPPORAG_ENABLED` feature flag; `/tanya` reverts cleanly to baseline |
| **G52-2 (Single-hop safety)** | Single-hop parity & latency | `>= 0.98` top-5 overlap on single-hop regression queries (`0 ms` bypass overhead); warm `retrieve()` p95 `< 500 ms` | Unit + `eval_hipporag_tanya.py` (`SYS-339`) | `$0` | Tighten trigger gate or flip `HIPPORAG_ENABLED=0` |
| **G52-3 (Memory & cost)** | Disk, RAM, and LLM budget | `data/hippo_graph.npz` `< 45 MB` disk; web lazy-load delta `<= +60 MB` RSS; `$0/day` extra LLM calls; `0` Qdrant re-indexing | `newsaggregator_test` integration + RSS probe (`SYS-339`) | `$0` | Prune low-weight co-mention edges to keep `.npz < 45 MB` and RSS `<= +60 MB` |

## Non-goals

- Deploying Neo4j, Memgraph, or any external graph database (ADR-009 rejected).
- Re-indexing Qdrant `news_l1` or `news_l2` collections with graph embeddings.
- Adding multi-turn LLM query decomposition, agentic ReAct tool loops, or extra LLM synthesis calls per `/tanya` query.
- Changing `/tanya`'s single-hop retrieval behavior or rendering interactive `<svg>` graph visualizations (covered by ADR-054 `SYS-341` #707).

## Consequences

- **User impact:** `/tanya` finally answers multi-hop conglomerate ownership, regulatory chain, and cross-case investigative questions with cited bridge articles and deterministic ownership/co-mention paths, while ordinary single-hop queries remain untouched and equally fast.
- **Operational load:** One nightly `< 30 s` `.npz` graph builder and one small, feature-flagged retrieval hook inside `web/query_processor.py` and `web/answer.py`.
- **RAM / cost:** `< 45 MB` disk artifact, `<= +60 MB` lazy-loaded web RSS, **`$0.00/day` extra LLM spend**, warm `retrieve()` p95 `< 500 ms`.
- **Reversibility:** High—controlled by a single `HIPPORAG_ENABLED` env flag and read-only `.npz` file; disabling it restores pre-ADR-052 `/tanya` instantly.

## Alternatives rejected

- **Deploy Neo4j + LLM entity-triple GraphRAG (Microsoft GraphRAG style):** Rejected on both cost and infrastructure—LLM triple extraction failed G2 (`0.567` precision, ADR-009) and Neo4j violates our single-host RAM ceiling and backup topology.
- **Run multi-step LLM query decomposition ("Sub-query 1 -> retrieve -> Sub-query 2 -> retrieve"):** Rejected because it doubles/triples per-query LLM spend and pushes `/tanya` latency well past the `< 500 ms` retrieval bar; 10-step `scipy.sparse` PPR finds the exact bridge entity in `< 15 ms` at `$0`.
- **Run HippoRAG unconditionally on every `/tanya` query without a trigger gate or cosine `>= 0.45` bridge filter:** Rejected because injecting graph neighbors into simple single-hop queries adds unnecessary latency and risks displacing exact lexical matches with tangential co-mentions.

## Tickets

- `SYS-339` (#705): Nightly `hippo_graph.npz` builder and trigger-gated HippoRAG multi-hop subgraph retriever for `/tanya`.
- **Reused existing references:** ADR-005 (RAG search), ADR-040 (Qdrant derived index & RAM budget), `SYS-320` (#680, clean-graph filter), `SYS-324` (#685, `W_eff` ownership edges).

# Architecture Review & R4 Evaluation Protocol: ADR-036
**Target Document:** `036-entity-timeline-event-atoms-and-pair-judge.md`  
**Date:** 2026-11-24  
**Focus:** Approach Validity, Technical Feasibility, Unit Economics ($0.50/day cap), and R4 Benchmarking Metrics

---

## Executive Verdict

| Dimension | Score | Summary Verdict |
| :--- | :--- | :--- |
| **Approach & Design** | **9.0 / 10** | Structurally eliminates mixed moments by inverting the typical LLM pipeline: deterministic complete-linkage atoms + symbolic vetoes guarantee purity at the leaves, while the LLM only acts as a conservative merge gate up the dendrogram. Failure modes degrade cleanly into *over-splitting* rather than *hallucinated/mixed events*. |
| **Technical Feasibility** | **8.5 / 10** | Flat versioned day-vectors (`.npy`/Parquet), MinHash syndication collapse (`datasketch`), and 4 SQL tables keep operations simple and avoid FAISS lock/generation coupling. Watch out for medoid semantic drift on multi-day branches and instruction-prefix sensitivity in `multilingual-e5-large-instruct`. |
| **Cost Efficiency** | **8.0 / 10** | $0.50/day (~2,500–3,500 pair calls) is realistic because syndication and tight atoms absorb obvious duplicates before the LLM runs. However, bidirectional judging (`both orders`) halves throughput, and salience-only budget ordering risks mega-entity starvation ("Prabowo-class" spikes). |

---

## 1. Approach & Architecture Critique

### What Works Exceptionally Well
1. **Corpus-Level Events with Entity Views (`events` $\bowtie$ `entity_events`):**
   * Decoupling event identity from individual entity pages solves cross-entity consistency. When a major event involves both a Minister and an Agency, both pages point to the exact same canonical event ID, and you pay to cluster and label it once.
2. **"The Tree Proposes, the Judge Approves" (Constrained Agglomerative Merging):**
   * Rejecting global distance cuts directly addresses the SYS-67 cosine inversion (where two distinct KPK cases sit at `0.20` while angles of one scandal sit at `0.23–0.45`).
   * Because atoms are complete-linkage leaves ("angles") and cannot-link vetoes block bad parent merges without blocking valid higher-level siblings, budget exhaustion or LLM downtime degrades into **over-split moments**—never mixed moments.
3. **Symbolic Hard Vetoes Before Neural Checks:**
   * Blocking merges on conflicting stated dates, key numbers, and disjoint co-entities before spending LLM tokens is high-leverage engineering. In Indonesian political/legal news, differing monetary figures (`Rp 12 M` vs. `Rp 45 M`) or suspect names are the cleanest deterministic separators.
4. **Lifecycle State Machine (Freeze + Tombstones + Hungarian Carry-Forward):**
   * Freezing moments after 3 quiet days and emitting tombstones with successor IDs protects downstream UI links and caches from nightly cluster-ID churn.

### Key Architectural Friction Points & Mitigations
* **Friction 1: The "Medoid Trap" on Multi-Day Branches**
  * *Risk:* When merging two higher-level branches (each containing 3–4 atoms across 48–72 hours), comparing only the two sides' single medoid articles can cause false rejections (e.g., Day 1 *Suspect Named* medoid vs. Day 3 *Suspect Detained* medoid lack bridging context) or hide a conflicting sub-angle inside one branch.
  * *Mitigation:* Feed the judge the medoid's headline/lead **plus** the union of extracted `[Dates, Key Numbers, Core Entities]` across all atoms in that branch.
* **Friction 2: Strict 72h Wall vs. Sliding Gap**
  * *Risk:* Indonesian policy and legal stories frequently span Friday announcements through Monday/Tuesday ministry responses (>72h from initial publication). A hard 72h cap from the root timestamp will artificially sever slow-burn stories.
  * *Mitigation:* Enforce the 72h window as a **maximum gap between the latest atom in a branch and the candidate atom** (sliding window), paired with the 3-quiet-day freeze rule.
* **Friction 3: Bidirectional Judging Overhead (`both orders` + `unsure = different`)**
  * *Risk:* Running every candidate pair twice (A vs. B and B vs. A) doubles token spend and creates a heavy bias toward over-splitting when the judge is conservative.
  * *Mitigation:* Measure position-bias flip rates in R4 (see Section 4). If structured extraction inputs reduce order-flip below 3%, drop bidirectional execution for high-confidence pairs and double your daily merge capacity.

---

## 2. Technical Feasibility Assessment

* **Vector Storage (`versioned day files` vs. FAISS):**
  * **Verdict:** Strong decision. For a 72h active window (typically 2,000–10,000 articles), exact pairwise cosine similarity in NumPy/PyTorch on CPU takes `<50 ms` per batch, requires zero index rebuilding, and avoids multi-worker write locks.
* **Encoder Choice (`multilingual-e5-large-instruct`, ~2.2 GB):**
  * **Verdict:** Feasible on a nightly batch worker, with one critical implementation caveat: `e5-large-instruct` expects an instruction prefix (`Instruct: <task>\nQuery: <text>`). Without an event-clustering task prompt, embeddings revert to topical similarity (re-introducing SYS-67). Ensure R2 evaluates task-specific prefixes.
* **Label Regeneration Guardrails:**
  * **Verdict:** Putting label generation behind a deterministic named-entity/number diff check with headline fallback guarantees that label spend stays negligible (<5% of daily budget) and UI titles remain stable while syndication trickles in.

---

## 3. Cost Efficiency Analysis ($0.50/day + $10 One-Time)

### Unit Economics Breakdown
Assuming a lightweight judge model (e.g., Gemini 2.5 Flash-Lite / GPT-4o-mini tier at ~$0.10–$0.15 per 1M input tokens) and ~550 tokens per pair prompt (~1,100 tokens total if run in both directions):
* **Daily Capacity:** `$0.50 / day` buys **~2,800 to 3,500 pairwise judge evaluations/day**.
* **Why this works:** MinHash (`datasketch`) collapses syndication first, and tight complete-linkage atoms absorb near-duplicate wire rewrites deterministically. The LLM only judges *cluster-to-cluster* bridges.

### The "Prabowo-Class Entity" Starvation Risk
* **The Vulnerability:** Spending `TIMELINE_DAILY_COST_LIMIT_USD` strictly *most-salient first* means a mega-entity (e.g., Prabowo, KPK, Bank Indonesia) during a major breaking news cycle could generate hundreds of candidate tree merges and consume 75–90% of the `$0.50` cap, leaving smaller entities completely unmerged (over-split) that night.
* **Recommended Budget Allocation Rule (Two-Bucket Scheduler):**
  1. **Bucket A — Global Salience Pool (65% of daily budget / ~$0.325):** Processes highest-salience candidate merges across the corpus, subject to a **per-entity soft cap** (e.g., max 15% of daily budget per single primary entity).
  2. **Bucket B — Tail-Entity Coverage Pool (35% of daily budget / ~$0.175):** Round-robin top-1/top-2 highest-similarity merges per active entity so every `/entitas` page gets baseline consolidation even on mega-news days.

---

## 4. R4 Evaluation Protocol: Maximizing Precision per Dollar

To validate ADR-036 before committing to build defaults, R4 should measure **cluster quality**, **judge calibration**, and **token economics** on a stratified benchmark set.

### 4.1 Stratified Evaluation Dataset Design
Do not evaluate on a uniform random sample of articles—that hides mega-entity saturation and KPK-style hard negatives. Construct **three distinct test slices** (e.g., 500–800 golden pairs total):
1. **Slice A — Hard Negatives ("SYS-67 Trap"):** Pairs from the *same domain/entity* within 72h that are *different* real-world events (e.g., two separate KPK bribery cases, two separate cabinet meetings on the same topic).
2. **Slice B — Multi-Angle True Positives:** Pairs from the *same* real-world event written from different angles (e.g., policy announcement vs. opposition reaction vs. market impact).
3. **Slice C — Mega-Entity Burst Days:** Full 72h corpus windows for 2–3 "Prabowo-class" entities to stress-test tree depth, medoid drift, and budget exhaustion.

### 4.2 Core Metrics & Target Gates

| Metric | Formula / Definition | Target Gate | Why It Matters |
| :--- | :--- | :--- | :--- |
| **1. Moment Mixing Rate (MMR)** | $\frac{\text{Moments containing } \ge 2 \text{ distinct ground-truth events}}{\text{Total generated moments}}$ | **< 1.5%** | Directly enforces the owner's #1 rule: *mixed moments are the worst failure*. |
| **2. Fragmentation Ratio (Over-Split Cost)** | $\frac{\text{Generated moments for ground-truth event } E}{\text{1 (ideal canonical moment)}}$ | **$\le 1.4\times$** (at $0.50/day) | Ensures strict purity doesn't degrade the UI into a raw list of unmerged singletons. |
| **3. Precision per Dollar ($P/\$$)** | $\frac{\text{True Positive Merges Approved}}{\text{Total Judge Spend (USD)}}$ | **Maximize** across prompt variants | Measures marginal recall gained per cent spent; tells you if bidirectional judging or event-line extraction pays for itself. |
| **4. Position-Bias Flip Rate** | $\frac{\text{Pairs where } \text{Judge}(A,B) \neq \text{Judge}(B,A)}{\text{Total bidirectional pairs}}$ | **< 3.0%** | If flip rate is $<3\%$ using structured prompts, you can safely disable `both orders` and **double daily merge capacity** for free. |
| **5. Symbolic Veto Recall Loss** | $\frac{\text{True Positive pairs blocked by hard vetoes}}{\text{Total True Positive pairs}}$ | **< 2.0%** | Verifies that date/number/entity hard vetoes don't accidentally block valid angles (e.g., a follow-up article citing a broader annual budget figure alongside the specific project figure). |
| **6. Medoid Drift False-Reject Rate** | Rejections on branch-level merges (size $\ge 3$) that are actually same-event | **< 10.0%** | Tests whether passing *medoid-only* vs. *medoid + branch entity/date union* is needed for multi-day trees. |

### 4.3 Specific R4 Ablations to Run ($10 One-Time Budget)
Run these four head-to-head experiments on the R4 benchmark (~$3–$4 total API cost):

1. **Prompt Representation Ablation (Raw Lead vs. Structured Card):**
   * Compare feeding raw `headline + first 2 paragraphs` (~700 tokens/pair) vs. deterministic extracted fields `headline + [who, what, when, numbers, location]` (~300 tokens/pair).
   * *Hypothesis:* Structured cards cut token cost by ~55% (doubling your daily pair budget) while reducing position-bias flips.
2. **Bidirectional vs. Single-Pass + Confidence Gate:**
   * Test running single-pass `(A, B)` for all pairs, and only triggering the reverse pass `(B, A)` when the model outputs `unsure` or low confidence.
3. **Top-$k$ + Medoid-Join vs. Constrained Agglomerative Tree:**
   * Benchmark the ADR's agglomerative tree against top-$k$ retrieval + medoid-join on **Moment Mixing Rate** and **Judge Calls per Day** (as specified in Decision 3).
4. **Budget Starvation Simulation ($0.25 vs. $0.50 vs. $1.00/day):**
   * Replay a peak news week under salience-only ordering vs. the **65/35 Two-Bucket Scheduler** to verify that tail entities stay readable during Prabowo-class news spikes.
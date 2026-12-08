# Implementation Guardrails for ADR-036 (R4/R5 Specification)

**Parent ADR:** `036-entity-timeline-event-atoms-and-pair-judge.md`  
**Date:** 2026-11-24  
**Scope:** Deterministic budget attribution for multi-entity pairs (`15%` fair-share cap) and noise-filtered branch card construction (`$0` code-built summary)

---

## 1. Multi-Entity Attribution on the 15% Fair-Share Budget Cap

### Problem Statement
Because `events` are corpus-level, a single candidate merge pair $(B_a, B_b)$ frequently shares multiple central entities (e.g., `Prabowo Subianto`, `Kementerian Keuangan`, and `Bank Indonesia`).
* Debiting the full judge cost against *every* entity in the pair causes a single merge to prematurely trip the `15%` cap for smaller entities that co-occur with a mega-entity.
* Checking only the highest-salience entity globally allows a mega-entity appearing as a secondary mention to keep consuming budget through uncapped co-entities.

### Rule: "Any-Uncapped Gate + Primary-Entity Debit"
1. **Queue Ordering:** Rank all pending candidate merge pairs $(B_a, B_b)$ globally in descending order of pair salience:
   $$\text{Salience}(B_a, B_b) = \max\big(\text{Salience}(B_a), \text{Salience}(B_b)\big)$$
2. **Entity Set Extraction:** For a candidate pair $(B_a, B_b)$, let $E_{\text{pair}} = E_{\text{central}}(B_a) \cup E_{\text{central}}(B_b)$ be the set of central entities attached to either branch.
3. **Eligibility Check (Before calling the Judge LLM):**
   * Let $B_{\text{entity}} = 0.15 \times \text{TIMELINE\_DAILY\_COST\_LIMIT\_USD}$ (e.g., `$0.075` on a `$0.50` daily cap).
   * Check if **at least one** entity $e \in E_{\text{pair}}$ still has remaining quota ($\text{spent}[e] < B_{\text{entity}}$).
   * **If ALL entities in $E_{\text{pair}}$ have reached $B_{\text{entity}}$:** Move the pair to a `deferred_queue` (do **not** discard it) and advance to the next pair in the main queue.
   * **Work-Conserving Drain:** Once the main queue completes, if daily budget still remains (`total_spent < daily_limit`), drain the `deferred_queue` in salience order ignoring the `15%` cap so unused budget is never wasted on quiet news days.
4. **Cost Attribution (After calling the Judge LLM):**
   * Debit the actual API cost $C_{\text{call}}$ **once** against the single **primary entity** $e^* \in E_{\text{pair}}$—defined as the entity in $E_{\text{pair}}$ with the highest `entity_salience` score (or mention prominence within $B_a \cup B_b$) that has not yet exceeded $B_{\text{entity}}$.

### Reference Implementation (Python)

```python
from collections import defaultdict
from dataclasses import dataclass


@dataclass
class CandidateMerge:
    pair_id: str
    branch_a_id: str
    branch_b_id: str
    salience: float
    # Map of entity_id -> entity's prominence/salience within the two branches
    entities: dict[str, float]


def run_budgeted_judge(
    candidates: list[CandidateMerge],
    daily_limit_usd: float = 0.50,
    fair_share_ratio: float = 0.15,
) -> tuple[float, dict[str, float]]:
    per_entity_cap = daily_limit_usd * fair_share_ratio
    entity_spent: dict[str, float] = defaultdict(float)
    total_spent = 0.0

    # Pass 1 ordering: strictly most-salient first
    queue = sorted(candidates, key=lambda c: c.salience, reverse=True)
    deferred: list[CandidateMerge] = []

    def process_candidate(cand: CandidateMerge, enforce_cap: bool) -> bool:
        nonlocal total_spent
        if total_spent >= daily_limit_usd:
            return False  # Daily budget exhausted

        # Entities in this pair that still have quota left
        eligible_entities = [
            (eid, score)
            for eid, score in cand.entities.items()
            if entity_spent[eid] < per_entity_cap
        ]

        if enforce_cap and not eligible_entities:
            deferred.append(cand)
            return True  # Skip for now; continue scanning queue for tail entities

        # Run cached pair judge (handles cache lookup + asymmetric reverse pass)
        verdict, call_cost_usd = evaluate_pair_with_cache(cand)
        total_spent += call_cost_usd

        # Debit cost once against the highest-prominence eligible entity
        pool = eligible_entities if eligible_entities else list(cand.entities.items())
        if pool:
            primary_entity_id = max(pool, key=lambda x: x[1])[0]
            entity_spent[primary_entity_id] += call_cost_usd

        apply_merge_or_cannot_link(cand, verdict)
        return True

    # Pass 1: Fair-share enforced
    for cand in queue:
        if not process_candidate(cand, enforce_cap=True):
            break

    # Pass 2: Work-conserving drain if daily budget remains
    for cand in deferred:
        if not process_candidate(cand, enforce_cap=False):
            break

    return total_spent, dict(entity_spent)
```

---

## 2. Branch Card Entity & Number Bloat Control

### Problem Statement
As a multi-angle moment accumulates 6–12 atoms over 3–7 days, taking the raw mathematical union ($\bigcup$) of all extracted entities, dates, and numbers across every leaf atom introduces peripheral noise:
* An opinion piece or reaction angle (Atom #9) may quote an unrelated commentator, reference a historical year (`1998`), or cite a tangential macro figure (`Rp 3.000 triliun APBN`).
* Including all peripheral extractions inflates prompt tokens and risks triggering false-negative rejections when the judge compares two genuinely related branches.

### Rule: "Medoid Anchor + Consensus Frequency Filter"
Build each branch card deterministically (`$0` LLM cost) using a two-tier selection rule that preserves **100% of the medoid's core facts** while promoting cross-atom facts only when they appear across **$\ge 2$ distinct atoms** (capped at fixed slot limits):

1. **Medoid Anchor (Always Included):**
   * Select the medoid atom $a_{\text{med}}$ (the atom whose centroid has the minimum average cosine distance to all other atoms in the branch).
   * Include $a_{\text{med}}$'s **headline**, **lead paragraph** (truncated to ~300 characters), **publication date**, and **all** of its extracted `core_entities`, `stated_dates`, and `key_numbers`.
2. **Cross-Atom Consensus Union (For branches with $\ge 2$ atoms):**
   * Count in how many distinct atoms within the branch each normalized entity, date, and number appears (`atom_doc_freq`).
   * Keep auxiliary items where `atom_doc_freq >= 2`.
   * Exclude items already present in the Medoid Anchor so nothing is duplicated.
   * Cap each auxiliary list (`extra_entities <= 6`, `extra_dates <= 4`, `extra_numbers <= 5`) sorted by `atom_doc_freq DESC`.

### Reference Implementation (Python)

```python
from collections import Counter
from dataclasses import dataclass


@dataclass
class EventAtom:
    atom_id: str
    published_at: str          # ISO-8601 timestamp
    headline: str
    lead: str
    core_entities: list[str]   # Normalized canonical entity names
    stated_dates: list[str]    # Normalized YYYY-MM-DD or explicit date strings
    key_numbers: list[str]     # Normalized figures (e.g., "Rp 45 miliar", "2 tersangka")


def build_branch_card(atoms: list[EventAtom], medoid: EventAtom) -> dict:
    # 1. Medoid anchor facts (guaranteed inclusion)
    anchor_entities = list(dict.fromkeys(medoid.core_entities))
    anchor_dates = list(dict.fromkeys(medoid.stated_dates))
    anchor_numbers = list(dict.fromkeys(medoid.key_numbers))

    if len(atoms) == 1:
        return {
            "span": medoid.published_at[:10],
            "atom_count": 1,
            "headline": medoid.headline,
            "lead": medoid.lead[:300],
            "entities": anchor_entities[:8],
            "dates": anchor_dates[:5],
            "numbers": anchor_numbers[:6],
        }

    # 2. Count distinct atom appearances across the branch
    ent_freq: Counter[str] = Counter()
    date_freq: Counter[str] = Counter()
    num_freq: Counter[str] = Counter()

    for atom in atoms:
        ent_freq.update(set(atom.core_entities))
        date_freq.update(set(atom.stated_dates))
        num_freq.update(set(atom.key_numbers))

    # Require consensus (>= 2 atoms) for non-medoid facts to filter one-off noise
    min_freq = 2

    extra_entities = [
        e for e, cnt in ent_freq.most_common()
        if cnt >= min_freq and e not in anchor_entities
    ][:6]

    extra_dates = [
        d for d, cnt in date_freq.most_common()
        if cnt >= min_freq and d not in anchor_dates
    ][:4]

    extra_numbers = [
        n for n, cnt in num_freq.most_common()
        if cnt >= min_freq and n not in anchor_numbers
    ][:5]

    timestamps = sorted(a.published_at[:10] for a in atoms)
    span = timestamps[0] if timestamps[0] == timestamps[-1] else f"{timestamps[0]}..{timestamps[-1]}"

    return {
        "span": span,
        "atom_count": len(atoms),
        "headline": medoid.headline,
        "lead": medoid.lead[:300],
        "entities": (anchor_entities + extra_entities)[:10],
        "dates": (anchor_dates + extra_dates)[:6],
        "numbers": (anchor_numbers + extra_numbers)[:8],
    }
```

### Rendered Judge Prompt Block (~180–240 Tokens Total)

```text
[BRANCH A] (span: 2026-11-20..2026-11-22 | angles: 4)
Headline: KPK Tetapkan Tersangka Baru Kasus Pengadaan Alat Kesehatan
Lead: Komisi Pemberantasan Korupsi (KPK) resmi menahan dua pejabat Kementerian Kesehatan terkait dugaan mark-up pengadaan alat kesehatan tahun anggaran 2025...
Entities: KPK, Kementerian Kesehatan, Budi Santoso, Andi Wijaya
Stated Dates: 2026-11-20, 2025-08-14
Key Numbers: Rp 45 miliar, 2 tersangka

[BRANCH B] (span: 2026-11-23 | angles: 1)
Headline: Penggeledahan Rumah Pejabat Kemenkes Sita Dokumen Proyek Alkes
Lead: Penyidik KPK menggeledah kediaman pribadi Andi Wijaya di Jakarta Selatan dan menyita sejumlah dokumen kontrak serta barang bukti elektronik...
Entities: KPK, Andi Wijaya, Kementerian Kesehatan
Stated Dates: 2026-11-23
Key Numbers: Rp 45 miliar
```

---

## 3. R4/R5 Telemetry & Verification Counters

Log these four lightweight metrics during the R4/R5 budget replays (`$0.25` / `$0.50` / `$1.00`) to validate the defaults:

| Metric | Definition | What It Validates |
| :--- | :--- | :--- |
| **`cap_deferrals_count`** | Number of candidate merges moved to `deferred` in Pass 1 due to the `15%` per-entity cap. | Confirms mega-entities ("Prabowo-class") trigger throttling on burst days. |
| **`tail_entity_coverage`** | $\frac{\text{Active non-mega entities with } \ge 1 \text{ judge evaluation}}{\text{Total active non-mega entities with queued merges}}$ | Verifies that tail entities are not starved during national news spikes. |
| **`deferred_drain_ratio`** | $\frac{\text{Deferred pairs processed in Pass 2}}{\text{Total deferred pairs}}$ | Measures how much spare capacity remains on normal days after fair-share passes. |
| **`card_truncation_rate`** | Percentage of multi-atom branches where `extra_entities` or `extra_numbers` hit the slice limit (`[:6]` / `[:5]`). | Ensures the slot caps aren't clipping genuine multi-angle consensus facts. |
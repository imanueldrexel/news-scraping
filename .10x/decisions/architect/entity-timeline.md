# Entity timeline (Linimasa): architecture and research design (architect, 2026-11-24)

**Status:** Proposed. ADR-036 (`.10x/adrs/036-entity-timeline-event-atoms-and-pair-judge.md`). The build waits for the research (R0-R5) and SYS-133.
**Inputs:**
- PM: `../product-manager/entity-timeline.md`.
- CTO: `../cto/entity-timeline.md`.
- Research: `reports/Entity timeline event salience.md` (academic) and `reports/Entity timeline current practice.md` (2024-2026 practice; it overturns parts of the first).

## Requirements
**Functional:**
- Per person or organisation with ≥ ~20 central articles, a newest-first list of moments.
- A moment is **one real-world occurrence** (owner 2026-11-24: the angles of one scandal on the same days are one moment).
- Each moment shows its date range, a label, N articles and M portals, and links.
- Moments are built only from articles where the entity is central (title or L1).
- Moments are ranked and filtered by salience.

**Non-functional:**
- **Never mix two events.** This is the gate. Over-splitting is the tolerated failure.
- A label is never a false fact.
- `/entitas` cold p95 < 1 s (#510), so no LLM call and no clustering at request time.
- **LLM:** a separate `TIMELINE_DAILY_COST_LIMIT_USD = 0.50`, logged as `timeline:<model>`, plus a one-off $10 for history (owner 2026-11-24). Extraction keeps its own $1.50 cap, which it already spends at ~$1.45/day.
- Nightly, inside the 21:00 extraction job's window.
- Python 3.9 venv, CPU only.

## Landscape (measured 2026-11-24)
**Volumes:**
- ~2,000 extracted articles a day.
- 7,142 persons and organisations have ≥ 20 mentions, 460 have ≥ 242, and 101 have ≥ 1,000.
- Prabowo: 243 articles a day on average, 1,057 at peak.

**In-house facts that decide the design:**
- SYS-67: two unrelated KPK cases sit 0.20 apart, while angles of one scandal sit 0.23-0.45 apart.
- SYS-147: no cosine floor separates "same thread" from "similar topic".
- SYS-67's grouping prompt returned `[]` for a cluster that held two KPK cases. An LLM merges clean pieces, but it does not spot contamination.

**Reuse:**
- `judge_panel` (OPS-53/54/55: strict AND, Wilson bounds, calibration).
- Per-feature cost caps (`LINKS_`, `TIEBREAK_`).
- The `build_comentions.py` nightly step, the precedent for a nightly derived table.
- `story_words.py` (content words and names) and the SYS-87 number-by-value check for the label pre-check.
- `encoder.json` revision pinning (SYS-61).
- MiniLM L1 vectors in NEWS_L1 (read-only here).

**Stack:**
- The venv already has scikit-learn 1.6.1 (complete linkage), scipy (Hungarian), faiss 1.11 and sentence-transformers 5.1.2.
- New for the build: `datasketch==2.0.0` (MIT; supports 3.9).
- Probably new: `intfloat/multilingual-e5-large-instruct`, ~2.2 GB. R2 decides.

## Alternatives
| | A. Corpus-level events, entity view (**recommended**) | B. Per-entity moments | C. No judge (vector atoms only) |
|---|---|---|---|
| Unit | One `events` table for the whole corpus; an entity's timeline = events where it is central in ≥ 1 member | A separate clustering per entity pool; the same occurrence is a different moment on each page | Strict complete-linkage atoms, labelled |
| LLM cost | One verdict per article pair, reused by every entity; one label per event | Pair cache reusable, but labels × entities, and splits can disagree between pages | Labels only (~$0.10/day) |
| Consistency | The Beijing visit is the same moment on Sugiono's and Wang Yi's pages | Can differ per page | Same as A |
| Risk | The corpus-wide candidate count is the cost driver | More labels; incoherent across pages | Prolific entities show one event as several moments |
| Role | Build target | Rejected | **A's degraded mode** when the budget is gone or the judge is down; built in, not a separate design |

Incremental online assignment (Event Registry style) is rejected. It is order-dependent and needs merge passes. A nightly recluster of the active window avoids both.

## Recommended architecture (A)

### Data flow (nightly, after extraction and co-mentions, in `run_scheduled_extraction.py`)
```
articles (new, extracted) ─► 1 event vectors (EVENT_VEC/, versioned)            no LLM
                           ─► 2 syndication collapse (MinHash + cosine)          no LLM
active window (last 72 h of members + new) ─► 3 atoms: complete linkage + vetoes  no LLM, pure by construction
                           ─► 4 tree: agglomerative merges over atom centroids, nearest-first (co-entity block)
                           ─► 5 each proposed parent merge -> pair judge (branch card vs branch card), cached ($0.50 cap)
                                  "same" -> build the parent; "different"/"unsure" -> cannot-link, try the next nearest
                           ─► 6 moments = parents; atoms = their angles (no transitive closure; untried = split)
                           ─► 7 stable IDs: Hungarian on member Jaccard vs last night; freeze after 3 quiet days
                           ─► 8 labels for changed non-singletons + fact pre-check; else headline
                           ─► 9 salience + entity_events rebuild ─► /entitas reads (SELECT only)
```

### Components and boundaries
| Module | Owns | Pure? |
|---|---|---|
| `core/event_vectors.py` | Embeds title + lead with the R2-chosen encoder and instruction. Writes `EVENT_VEC/<yyyymmdd>.npz` (ids + float16) and `EVENT_VEC/encoder.json`. Refuses to mix revisions. | I/O at the edges |
| `core/syndication.py` | Canonical groups: earliest publication wins; copies count toward volume, not toward outlets. | pure |
| `core/event_atoms.py` | Complete linkage at the R3 cut. Hard vetoes: conflicting stated dates, conflicting key numbers by value, disjoint non-target co-entities. | pure |
| `core/event_card.py` | **The branch card** (review 2026-11-24; spec: `adr_036_implementation_guardrails_fair_share_budget_branch_card_builder.md` §2, adopted with changes), built by code with no LLM, ~180-240 tokens a pair: **medoid anchor + consensus**. The medoid article's headline, lead (~300 chars) and all its facts; then facts found in **≥ 2 distinct atoms** of the branch, at most 6 extra entities, 4 extra dates and 5 extra numbers, most frequent first. Facts are matched by **meaning, not string**: entities by `entity_id`, numbers by value (SYS-87 parser), dates only when stated as absolute dates. **Vetoes:** atom-level vetoes use each article's full facts; branch-level vetoes use the card's facts, so a one-off reaction-piece figure cannot block a true merge (safe, because a branch is already pure by construction). R4 decides between raw lead and the card. | pure |
| `core/event_judge.py` | The "same event?" prompt over two branch cards: argument by argument; unsure = different; strict JSON. Asked once; **only a "same" is re-asked in the reverse order** to confirm, so "different" and "unsure" cost one call. Has a budget, a cache and a resumable queue. | LLM through `Summarizer`/`ask_json` |
| `core/event_moments.py` | Judge-gated agglomeration: a nearest-first merge queue over atom centroids, cannot-links from vetoes, parents = moments, atoms = angles. Also the ID carry-forward, freeze, tombstones and successor links. The judge is injected, so the module stays pure. | pure |
| `core/moment_label.py` | One call per changed non-singleton moment. Pre-check: every name (`story_words`) and number (by value) must occur in a member. On a refusal, the medoid headline. | LLM |
| `core/moment_salience.py` | The report 1 formula (canonical V, D_eff, Kleinberg burst against the entity's own share with s=2, γ=1, refer-back) plus display rules. | pure |
| `scripts/build_timeline.py` | The composition root: run lock aware, one `crawl_log` row `task='timeline'`, a Telegram line, exit 1 on failure. | |
| `web/entity_pages.py` | Adds `_timeline(store, entity_id)`: one SELECT on `entity_events ⋈ events`. | SELECT only |

Event vectors are **not FAISS**. They are day files, read per window, so the run lock and the SYS-53/56 generation machinery do not apply. Each write is a temp file plus rename. Batch clustering needs no ANN index: a 72 h window is about 6k articles, and the per-day blocks are smaller still.

### Data model (one migration, `scripts/migrate_entity_timeline.sql`; DBT-22 applies)
- `events`:
  - ids: `event_id bigserial` (never reused), `status` (active / frozen / retired), `successor_id`;
  - dates: `first_date`, `last_date`, `event_date` (most-mentioned date, else the average; never the earliest);
  - label: `label`, `label_member_hash`, `label_model`, `label_refused`;
  - counts: `n_articles`, `n_canonical`, `n_outlets`;
  - `updated_at`.
- `event_members`: (`event_id`, `sitemap_id` unique, `canonical_sitemap_id`, `atom_key`).
- `event_pair_verdicts`: (`a_sitemap_id` < `b_sitemap_id`, `prompt_version`, `verdict` same / different / unsure, `orders_agree`, `model`, `created_at`), unique on (a, b, prompt_version). This is the cache, and rejections are kept.
- `entity_events`: (`entity_id`, `event_id`, `central_count`, `salience`, `shown`), rebuilt nightly the way `entity_comentions` is.

### Budget and rationing
- `TIMELINE_DAILY_COST_LIMIT_USD = 0.50` for spend under `timeline:` (judge and labels).
- **Order:** cache hits ($0); then labels for moments that are already merged; then judge pairs in descending atom salience, so top entities are merged first.
- **Per-entity fair share** (review 2026-11-24; spec §1, adopted with changes). The rule is "any-uncapped gate + primary-entity debit":
  - **Gate:** a pair is judged while **any** of its gate entities is under `TIMELINE_ENTITY_SHARE` (proposed 0.15) × the cap.
  - **Gate entities:** the central PERSON/ORG entities of either branch that have a timeline (at or above the floor). Locations never count, otherwise "Indonesia" or "Jakarta" would make every pair eligible.
  - **Debit:** the actual cost is charged once, to the most prominent eligible entity. Cache hits cost $0.
  - **Deferred queue:** a pair whose gate entities are all capped waits there. It is **drained in salience order, cap ignored**, while budget remains, so quiet days waste nothing.
  - **Round-based frontier:** the tree's proposals change after every approved merge (a new parent, a new centroid), so the scheduler runs in rounds:
    1. every active branch proposes its single nearest next merge;
    2. the round's proposals are ranked by pair salience (max of the two branches) and gated;
    3. the verdicts are applied;
    4. the proposals are recomputed.

    The spec's static sorted list is not used.
  - **Known loophole, measured not fixed:** a capped mega-entity's pairs continue when charged to an uncapped co-entity. `tail_entity_coverage` shows whether this starves tail pages. A second check on the mega-entity's own share is added only if it does.
  - The review's 65/35 two-bucket pool stays **deferred**.
- **When the cap is reached:** stop and leave the rest split. The next night resumes the queue.
- **Window:** a candidate atom may join a branch when it is within **72 h of the branch's latest atom** (a sliding gap, so Friday-to-Tuesday stories survive). The branch's **total span is capped at 7 days**, so a weeks-long scandal becomes several moments and the arcs layer tells the longer story.
- **History:** `build_timeline.py --history --budget 10`, one time, newest first, top-460 entities first.
- Event-line extraction is **not** in v1. R4 tests whether it is worth adding to the extraction call; that would be a separate ticket with its own extraction cost.

### Failure modes
| Failure | Effect | Guard |
|---|---|---|
| Judge down or budget gone | Pairs unjudged | Atoms stay separate moments (over-split, never mixed); the queue resumes |
| Chaining through a bridge article | Two events merged | Complete-linkage atoms; every parent merge judged medoid-to-medoid; no transitive closure |
| Tree order dependence | An early approved merge shapes later ones | Every merge is still judged; cannot-links re-route the queue; R4 measures the effect of shuffled order |
| Hot-entity mega-moment | A Prabowo blob | Alarm when the largest moment's share of an entity-day exceeds its trailing p95; 7-day span cap; later developments become new moments |
| Mega-entity budget starvation | Tail pages unmerged on burst days | Per-entity soft cap (0.15); R5 budget replay at $0.25/$0.50/$1.00 |
| Medoid trap on multi-day branches | False reject, or a conflicting sub-angle hidden in a branch | The judge sees branch cards (the union of dates, numbers and entities across the atoms), not medoids alone; R4 reports false rejects on branches of ≥ 3 atoms |
| A veto blocks a true angle (e.g. a follow-up quoting an annual figure) | Recall loss | R2/R4 report veto recall loss on panel-confirmed positives (target < 2%); a veto rule that loses more is loosened on dev before the build |
| Same trigger, different arguments | LLM over-merge | Vetoes (dates, numbers, co-entities); an argument-by-argument prompt; both orders |
| Contamination-blind judge (SYS-67) | Gate blind | Precondition: the panel flags ≥ 95% of spliced moments |
| ID churn | Stale labels, page flicker | Hungarian carry-forward (Jaccard ≥ 0.5); label cache keyed by member hash; carry-forward share in the Telegram line |
| Encoder or revision change | Thresholds silently invalid | Versioned EVENT_VEC with `encoder.json`; a refusal on mismatch; the frozen dev pair set re-scored on any change |
| Job crash mid-run | Partial state | Compute in memory, write all of stage 7-9 in one transaction; the previous night stays live |
| Label hallucination | False fact | Deterministic pre-check, then the headline fallback; the gate run judges faithfulness |

## Research experiment (before any build ticket; ADR-035)
All of it runs offline under `scripts/experiments/timeline_*.py`, with an EXPERIMENTS.md entry for each stage. Spend is logged `eval:` and estimated at **$3-5**.

**New `judge_panel` tasks:**
- `event_pair` (same event?);
- `moment` (purity: every member reports one occurrence);
- `moment_label` (support + aboutness).

**R0, draws:**
- 30 dev entities, seed 20261124, stratified 10 / 10 / 10 by tier: ≥ 1,000, 242-999 and 20-241 mentions.
- The last 60 days of central articles.
- **Burst slice** (review 2026-11-24): the full 72 h windows around the peak day of 2-3 top-tier dev entities (e.g. Prabowo's 1,057-article day), to stress tree depth, branch cards and the budget.
- The test entities are a fresh draw from the remaining entities, made only for the gate run. Dev and test never share an entity.
- Every "golden" pair or moment is panel-confirmed at the Wilson bound (ADR-035), never hand-labelled.

**R1, syndication:**
- MinHash Jaccard ≥ 0.8 against cosine ≥ 0.95 with title Jaccard ≥ 0.6, both within ±24 h.
- The panel judges 100 merged groups of each rule.
- Report the Indonesian syndication rate (no source has it).

**R2, encoder:**
- Silver pairs, confirmed by `event_pair` at the Wilson bound:
  - ~300 positives: cross-outlet, non-copy, ≤ 48 h;
  - ~300 **hard negatives**: same entity, ≤ 48 h apart, disjoint non-target co-entities and numbers.
- Arms:
  - stored MiniLM L1;
  - e5-large;
  - e5-large-instruct with an event instruction, and with a topic instruction as the control;
  - bge-m3 (optional, another 2.2 GB).
- Metric: hard-negative AUC.
- Adopt instruct only if it beats both incumbents beyond the dev CI.

**R3, atom cut:**
- Sweep the complete-linkage cut on the R2 winner until no hard negative merges.
- Report atom sizes, the singleton share and the pairs left for the judge, per tier.

**R4, judge:**
- Judge-model mixing rate: "same" verdicts on panel-confirmed hard negatives, with unsure = different.
- Recall on positives.
- **Input arms** (amended after the review, 2026-11-24): raw title + lead (~700 tokens a pair) vs the code-built branch card (~300). The card replaces the earlier "LLM event line" arm, so no extraction change is tested or needed. An LLM event line is tried only if both arms miss the bar.
- **Position bias:** run both orders on the whole R4 sample and report the flip rate. **Decision rule:** if the flip rate is < 3% on the winning input, the build drops the confirming reverse pass, roughly doubling merges per dollar.
- **Veto recall loss:** the share of panel-confirmed same-event pairs blocked by each veto (dates, numbers, co-entities), reported per veto.
- **Precision per dollar:** approved true merges per $ for each arm.
- **Branch false-reject rate:** panel check of rejected merges between branches of ≥ 3 atoms (target < 10%, reported).
- **Moment-formation arms** (amended 2026-11-24):
  - (a) **tree proposes, judge approves**: nearest-first agglomeration with cannot-links (primary);
  - (b) top-k = 8 candidates + a medoid join.

  Compare mixing in the resulting moments, judge calls per day per tier, and the duplicate rate. Also check (a)'s order dependence: re-run with the merge queue shuffled within ties and report how much the moments change.
- Calls per day and $ per day at the 72 h window, projected for each tier.
- The production judge (one model) must not be the label model. The panel stays two-family, strict AND.

**R5, end to end on dev:**
- Run the full pipeline over 60 days with a simulated $0.50/day.
- Judge calibration: ≥ 95% of spliced moments flagged, ≤ 3% false fails on syndication-pure moments, kappa reported.
- Purity: LB ≥ 0.90 on 100 non-singleton moments with ≤ 5 fails.
- Labels: LB ≥ 0.95 on 118 with ≤ 2 fails.
- Date sanity 100%.
- Reported:
  - the duplicate rate, the adjacent-day ratio, the salience ablation, the largest-moment alarm and the cost;
  - the plain moment-mixing rate next to the Wilson gate (the review's < 1.5% is a point estimate; the gate stays the bound, owner 2026-11-24).
- **Budget replay** ($0 extra): judge one busy dev week once with no cap, then replay the cached verdicts under $0.25, $0.50 and $1.00 a day, with and without the fair share. Report duplicates and unmerged tail pages per tier at each price.
- **Telemetry counters** (spec §3), logged per replay and later in the nightly `crawl_log` note:
  - `cap_deferrals_count`;
  - `tail_entity_coverage`: the share of active entities under 1,000 mentions with queued merges that got at least one judgment;
  - `deferred_drain_ratio`;
  - `card_truncation_rate`: the share of multi-atom cards that hit a slot cap.

**Gate run:** R5 repeated on the fresh test entities. A PASS releases the build ticket. A FAIL starts a method search on dev (owner rule: one check never decides a required feature); the bar is never lowered.

## Migration path
1. Research R0-R5 (this file).
2. ADR-036 accepted with the measured defaults.
3. The build tickets after SYS-133 PASS:
   - (a) vectors + syndication + atoms;
   - (b) judge + moments + IDs;
   - (c) labels + salience + `entity_events`;
   - (d) the `/entitas` section.
4. The history run ($10).
5. QA gates (`live:` panel runs).

Nothing touches NEWS_L1/L2, extraction or the newsletter.

## 2026-11-29 (night): ADR-036 amendment proposed: frame-keyed core moments (owner chose "frame unit + E1/E2")

**Assumptions overturned.** Three dev rounds overturn two assumptions of this design:
- "Complete-linkage atoms are pure by construction" is false: 4 of SYS-254's 13 failures are single e5 atoms (17 vs 27 Nov; 60% vs 80%; Sulbar vs Sultra chapter).
- "The judge decides merges" plateaus at 83-87/100. A stricter rubric and a worst-pair edge check do not move it.

**Amended pipeline (research first; SYS-255 E1 is the kill test):**
1. **Frames.** Per article, the LLM writes `{actor (+office/branch), action (closed list), event_date (ISO, relative resolved vs publication time), date_kind, key_numbers [value, unit, measure], is_roundup}`. In production these are extra fields on the extraction call.
2. **Frame conflict.** `frame_conflict(a, b)` returns one of:
   - `conflicting_event_date` (same date_kind);
   - `conflicting_number` (same measure);
   - `different_actor`;
   - `different_action`.

   A missing slot never conflicts, but it cannot satisfy agreement either.
3. **Atoms.** e5 complete linkage plus a frame cannot-link on every member pair, enforced in code; there is no LLM merge inside an atom.
4. **Moments.** Merges happen only inside an actor+action-compatible bucket, with the pair judge for recall. Every member pair stays frame-compatible: the star check runs against all members, not the medoid.
5. **Linked rows.**
   - Reactions: a different actor, the same story, within 72 h.
   - Follow-ups: the same actor, a later event_date, the same story.

   Each becomes its own row linked to the core (`event_links`: core_event_id, linked_event_id, kind reaction / follow_up). Linked rows are not counted in the core's N/M and not covered by its label.
6. **Labels.** Written from the shared frame, then the existing name/number pre-check.

**What frames replace.** `event_card.veto`'s current limits are what frames replace:
- absolute dates only;
- numbers bound only to a unit word;
- actors compared only as disjoint entity sets;
- branch consensus only.

**Data-model delta for the build lane:** `article_frames` (or columns on articles) and `event_links`. The ADR text is updated when E1 reports.

## 2026-11-29 (late night): after SYS-255, E1 = KILL for the v1 rule; owner chose option B (proposed design, bars are proposals)

**What E1 settled.** The v1 frame rule (exact slot equality, any conflicting pair splits the moment) flags 12/13 mixed and 74/87 pure moments. A $0 recount on the cached frames (EXPERIMENTS.md, SYS-255) shows the cause is pair-level inconsistency, not a few outliers: 617/903 pairs inside pure moments conflict (28/38 for 2-article pure moments), no slot alone clears both bars, and `conflicting_number` fired 4 times on pure pairs and never on mixed. Any-pair splitting also compounds with moment size.

**B = three research tickets and a drafted floor build, one round, a stop.**

### E3: the floor's price (SYS-256, script `timeline_r9_floor.py`)
- Rows: central articles after `evorg2`, syndication-collapsed (MinHash >= 0.8, +-24 h, earliest canonical). Multi-article rows are the only grouped rows.
- Measured: share of central articles in a multi-article row; the frozen `moment` panel's purity of those rows (<= 100, seed 20261124); rows per entity-month by tier.
- PASS = Wilson 95% LB >= 0.90 (the same bar), UNDERPOWERED below 58 rows. A FAIL sends the rows to the frame check or to single-article rows.

### E1b: frame rule v2 on a fresh draw (SYS-257 draw, SYS-258 test, script `timeline_r10_frames_v2.py`)
- **Frame v2 slots.**
  - `actor_id`: chosen from the article's own candidate list (its `entity_mentions` ids and names) or null; a name the model writes is never compared.
  - `actor_branch`: the region/branch as stated, or null.
  - `action`: v1's 15-item list; its class in code: statement {announce, state, respond, warn, propose}, act {decide, meet, visit, arrest, charge, rule, appoint, launch}, figures {report_figures}; `other` is missing.
  - `event_date`, `date_kind`, `key_numbers`, `is_roundup`: as v1.
- **Rule v2.**
  - Date: `occurred` conflicts at a gap of >= 2 days; scheduled/deadline/target at any gap; a date outside [publication - 60 d, publication + 120 d] is missing (year typos).
  - Actor: two non-null ids that differ; or one id and two non-null branches sharing no token.
  - Action: two different classes, neither `other`.
  - Number: v1's.
- **Moment rule, two pre-registered arms** (so a pass has a family-wise risk of about 10%, which the held-out gate run still decides):
  - `any`: the moment is frame-split when any pair conflicts;
  - `consensus`: it is frame-split when one member conflicts with more than half of the others (a 2-member moment: its pair).
- **Fresh draw.** Dev B: seed 20261201, disjoint from R0's entities (SYS-257). SYS-254's winner arm is formed cold on it (`~$0.45`, ~2.5 h, ~9.5 GB: close memory-heavy programs). 200 non-singleton moments are sampled and labelled by the frozen `moment` panel; frames are extracted for their articles (`~$0.30`); cap $1.50.
- **Bars (proposal for the owner to veto).** They keep E1's strictness at the conservative end of an interval: per arm, mixed frame-split one-sided Wilson 95% LB >= 0.50 (E1's 9/13 is 0.69) and pure frame-split UB <= 0.20 (E1's 15/87 is 0.17). About 26 mixed moments are expected, so the mixed bound is wide; a pass needs a point estimate near 0.69.
- **Reported, not gated:** the same rules on dev A's 100 moments with v2 frames (drift between draws), per-slot ablation, refusal rate.
- **Stop.** KILL ends the frame unit. The owner then chooses the floor alone or the story unit (parent story, dated developments under it). No round 2 of E1b without a new owner decision.
- **Not tried here, on purpose:** frames as judge input (SYS-254 showed the judge plateaus), loosening any bar, re-scoring dev A.

### Build lane delta
- Draft 0 (new): **floor v0** `Linimasa` rows: central, salience-ranked headline rows with syndication groups as the multi-article rows. Filed only after SYS-256 has an EXPERIMENTS entry and SYS-133 passes QA (write-ticket rule 8). It reuses the planned `events` store and `scripts/build_timeline.py` skeleton without the judge steps, so the frame arm can later replace its grouping.
- The frame-keyed arm (frames in extraction, `article_frames`, `event_links`) stays unfiled until E1b passes and a held-out gate run passes.

## 2026-11-30 (evening): after SYS-258 (frame unit closed): floor v0 design (ADR-038) and the story-unit experiment E4

### Floor v0
Designed at `.10x/adrs/038-entity-timeline-floor-v0.md` (proposed). In one paragraph: a nightly thin table `entity_timeline_rows` of syndication copy groups of central, `evorg2`-filtered articles for the 8,301 persons/organisations with >= 20 mentions; salience v0 = the report's `ln(1+V) * F_div * F_burst` (no retrospective term, no coverage gate); display = key days (one row a day, week top 3 plus the entity's top decile, <= 12 a month); one shared central rule; a keyset-paginated SELECT at request time. Two tickets (build, page).

### E4: can a story unit (parent story, dated developments) pass a calibrated panel?
**What changes against ADR-036.** The unit is looser: a story is one affair (a case, a policy, a deal) over days; developments, reactions and different actors inside it are fine; two affairs that only share the entity and a topic are not (two KPK cases). The frame work showed that per-article slots cannot tell these apart, so the **judge decides membership** and the code only proposes and bounds.

**Method (reuses SYS-254's machinery, new parameters).**
- Leaves are floor rows (copy groups), not atoms; the candidate tree is the nearest-first agglomeration of `event_moments` over e5 centroids, window 30 days, branch span <= 30 days (SYS-254 used 72 h and 7 days).
- Every parent merge is approved by the cached pair judge with a **story** guide; unsure = different; a merge re-asked in reverse order. This is the one change of rule: the guide, not the code.
- Evidence floor for a candidate pair: at least one shared above-median-IDF co-entity or title keyword (report 1), since cosine alone cannot separate thread from topic (SYS-147).

**The panel task is the first deliverable (E4a).** `jp.STORY = Task("story", ("one_story", "mixed"), "mixed", "data/timeline_eval/story_guide.md", ...)` over a group of <= 8 articles (headline, date, lead). Guide, in short: same affair and principal participants = `one_story` regardless of date, actor role or action; same entity and topic but different affairs = `mixed`. **Calibration without hand labels (ADR-035, OPS-54):**
- positives: groups built from script-verified anchors (shared >= 12-token quote across <= 7 days; SYS-256's pure multi-article rows);
- negatives: same-entity, same-month pairs with disjoint non-target entity sets and different `event_type` (R2's silver negatives are the starting set);
- the panel's recall on positives and specificity on negatives, and Cohen's kappa against the constructed labels, must clear the OPS-54 floor before E4b may use it. A panel that cannot pass its calibration ends E4 as INVALID, not as a result.

**E4b: measurement on a fresh draw C.** `timeline_r0_draws.py --seed <new> --exclude-draw dev A and dev B` (SYS-257 supports it), cold formation, the story panel on >= 200 groups. KEEP when the one-sided Wilson 95% LB of `one_story` >= 0.90; also reported, never gating: share of central articles in a multi-article group (the floor's 2.3% is the bar to beat), groups per entity-month, median span in days, share of groups with >= 2 distinct dates, and the largest group's size (anti-vagueness: a catch-all parent shows up as a long span and a huge group).

**Budget.** Pair judge: SYS-258's cold run on dev B (30 entities) had spent $0.26 after 200 of its 247 components, so a draw of 30 entities is about $0.3-0.5 with the 72 h rule; a 30-day window proposes more pairs, so the cap, not this estimate, is the guard; story panel on 200 groups with two judges is about $0.05; cap E4a $0.50, E4b $2.00, all `eval:`. Production cost is unmeasured; if E4 passes, the nightly judge spend must fit the `TIMELINE_DAILY_COST_LIMIT_USD = 0.50` the owner granted, to be priced in the build ticket, not assumed.

**Risks and what E4 does not answer.**
- A looser definition passes more easily; the report-only metrics are what stop a vague parent from passing as a result.
- The pair judge (deepseek) and one panel judge are the same model, as in SYS-254; report the glm-only verdict next to the strict AND, and read a deepseek-heavy pass with caution (CTO to rule).
- Merge-judge races: SYS-254's script and SYS-258's cold judge can answer one key twice and shift a sample (EXPERIMENTS 2026-11-30). Fix the per-key lock before E4b's cold run.
- Not answered: whether readers want stories over key days; the page wording; the production cost.

**Stop.** E4b KILL ends the story unit; the floor stays the page and the owner decides whether to keep investing in the timeline. E4a INVALID ends E4 without a result.

### Data and ticket delta
E4 needs no schema. If it passes, the build adds a nullable `story_id` and `stories` (label via ADR-036's label path), as its own tickets after a held-out gate run.

## 2026-11-30 (night): owner prefers ADR-036 and calls it good enough; the build lane goes ahead

**Owner direction:** "I like ADR-036 more, and I think it's already good enough now." That is the owner changing their own frozen purity bar (0.90), which is the owner's call. This section records what the decision rests on, what it costs, and what replaces the bar, so QA can check against a written contract, not a mood.

**Consequences for the plan.**
- ADR-038 (floor v0) is withdrawn: its rows are ADR-036's atoms at zero budget, so a separate table would build the same rows twice. Floor tickets A and B are not filed.
- E4 (story unit) is not needed. It was the route to higher purity; with the bar accepted it is dropped. Nothing was filed for it.
- The frame unit stays closed (SYS-255, SYS-258).
- The build lane in this file's "Migration path" is next: (a) vectors, syndication, atoms; (b) judge, moments, ids; (c) labels, salience, `entity_events`; (d) the `/entitas` section; then the history run ($10) and QA's `live:` panel runs. Two pieces from ADR-038 fold in: the shared central rule `core/entity_central.py` (parity with `timeline_eval.load_rows` on dev A's 30 entities) goes into (a); the salience module (the report's formula) into (c).

**Which arm.** Build on SYS-252's `central_anchor_c000`, not SYS-254's. Both reach 87/100 on dev A, but SYS-252's arm passes label support (117/118, LB 0.963) and SYS-254's fails it (115/118, LB 0.938 against 0.95); SYS-254's edge check refuses 263 of 656 merges for no purity gain over SYS-252's. SYS-252's arm projects `$0.160` a day of judge spend, inside the owner's `$0.50`. It has not been run on dev B, so the first build ticket measures it there once (about $0.5 cold, `eval:`).

**What "good enough" rests on (all measured).**
| Evidence | Number |
|---|---|
| Dev A, strict panel purity | 87/100, Wilson LB 0.805 (13 mixed) |
| Dev B, a fresh untuned draw, SYS-254's arm (SYS-258's cold run) | 175/200 pure, LB 0.831 |
| Pooled | 262/300, LB 0.838, mixed rate at most 0.162 |
| Panel strictness | the panel is a strict AND of two judges; in SYS-252's 13 failures both said mixed on 4 and the judges split on 9 |
| Panel false-fail on script-verified pure anchors (OPS-63) | 9.3% on the strict AND (upper bound 12.5%), 4.2% if split verdicts are adjudicated: part of the 13% is the panel being wrong |
| Dates | `date_sanity` 2,051/2,051 and 1,781/1,781 |
| Labels (SYS-252 arm) | 117/118 supported |

**What it costs, said plainly.** On the strict panel about 1 moment in 8 holds a related but different occurrence. The failures read in SYS-252 were follow-ups days later, reactions to a statement, a changed decision (interim to final dividend) and conflicting figures, not two unrelated stories. The page shows a moment's angles, so a reader can see "60% next year" beside "80% in 2029". It is above the owner's original 1.5% reference mixing rate, so the contract below keeps a live measure.

**Proposed acceptance that replaces the 0.90 gate (the owner confirms the numbers before tickets are filed).**
1. **Ship bar:** the chosen arm's strict-panel purity, one-sided Wilson 95% LB >= 0.80 on 200 sampled moments of a fresh draw (dev B for the first measurement). The SYS-254 arm already shows 0.805 and 0.831; the SYS-252 arm has the first number only.
2. **Unchanged:** label faithfulness >= 0.95 (a label is never a false fact), `date_sanity` 100%, spend under `TIMELINE_DAILY_COST_LIMIT_USD`, `/entitas` cold p95 < 1 s.
3. **Live monitor:** a weekly sample of 100 moments from the production table, graded by the frozen `moment` panel (about $0.02), written to `crawl_log` and the Telegram line. An LB below 0.75 puts the block behind its off switch until the owner decides. This replaces the 0.90 gate with a measure that keeps running, which is also what ADR-035 asks of a quality bar.
4. **Not a hand check:** every item is a script or the panel.

**Risks.** The panel's own error means the true purity is uncertain in both directions; the monitor, not these dev numbers, is the evidence after launch. Prabowo-class entities are the hardest case (SYS-241 R5 measured the budget at a busy week's `$0.18`); the per-entity fair share in the Budget section governs them. The SYS-254/258 pair-judge same-key race should get its per-key lock in ticket (b).

## 2026-11-30 (night, later): owner confirmed the acceptance; build lane outlined for the PM

**Confirmed (owner, 2026-11-30):** the acceptance above stands as written (ship bar LB >= 0.80 on 200 moments of a fresh draw; labels >= 0.95, `date_sanity` 100%, cost cap, p95 < 1 s unchanged; weekly live panel sample of 100 moments, off switch below LB 0.75). It replaces the 0.90-on-100 gate for this build only; the panel, the guides and the label bar are untouched.

**What already exists** (built in the research lane, SYS-236..240): `core/syndication.py`, `core/event_atoms.py`, `core/event_card.py`, `core/event_moments.py`, `core/moment_anchors.py`, and the constants `TIMELINE_DAILY_COST_LIMIT_USD` (0.50) and `TIMELINE_ENTITY_SHARE` (0.15). **Still to build:** `core/event_vectors.py`, `core/entity_central.py`, `core/event_judge.py` (the production pair judge; research used scripts), `core/moment_label.py`, `core/moment_salience.py`, `scripts/migrate_entity_timeline.sql`, `scripts/build_timeline.py`, the `/entitas` section and the monitor.

**CTO point still open, not blocking:** the pair judge and one panel judge are the same model. Default until the CTO rules otherwise: the weekly monitor reports the glm-only verdict next to the strict AND, and a deepseek-heavy drop is read with that caution.

**Five tickets, each within 5 ACs (the PM files them in this order; each later one needs the earlier one QA-passed).**

**T1, nightly atoms, no LLM (P1).** `event_vectors.py` (day files `EVENT_VEC/<yyyymmdd>.npz` with `encoder.json`, refuses to mix revisions), `entity_central.py` (the shared rule, `/entitas` imports it), `migrate_entity_timeline.sql` (the four tables of ADR-036: `events`, `event_members`, `event_pair_verdicts`, `entity_events`), `build_timeline.py` steps 1-3 (vectors, syndication, atoms) as its own `crawl_log` row `task='timeline'`.
- AC1 unit: encoder-revision mixing raises; day files are written by temp file plus rename.
- AC2 live: `entity_central` agrees with `timeline_eval.load_rows` on dev A's 30 entities (100%), and `entity_pages` imports it.
- AC3 integration: the migration applies (DBT-22) and the atoms step is idempotent; a late copy joins its group.
- AC4 run: 3 nightly runs complete with row counts and runtime recorded.

**T2, pair judge, moments, ids (P1).** `event_judge.py` (the strict `event_pair_guide.md` prompt over branch cards, unsure = different, a "same" re-asked reversed, cached in `event_pair_verdicts`, a per-key lock so one key is one call), the round-based fair-share scheduler (ADR-036 Budget section), ID carry-forward and freeze in `event_moments`. The SYS-252 arm's rules (`central_anchor_c000`).
- AC1 unit: cache hit costs $0; one key asked by two threads makes one call; the cap stops the night and leaves the rest split.
- AC2 unit: stable ids across nights (Hungarian on member Jaccard), freeze after 3 quiet days.
- AC3 integration: a night is idempotent on cached verdicts; `timeline:` usage is logged and never crosses `TIMELINE_DAILY_COST_LIMIT_USD`.
- AC4 live: the ship bar. SYS-252's arm formed cold on dev B, 200 sampled moments, the frozen `moment` panel, strict AND: Wilson LB >= 0.80, spend <= $1.00, `eval:` only.

**T3, labels, salience, `entity_events` (P1).** `moment_label.py` (one call per changed non-singleton moment; pre-check: every name and number by value occurs in a member, else the medoid headline), `moment_salience.py` (the report's formula), the nightly `entity_events` rebuild with the display rules (<= 1 moment per day, week top 3, p90, <= 12 a month).
- AC1 unit: the pre-check refuses an invented name or number; salience and selection are deterministic.
- AC2 live: label faithfulness, the frozen `moment_label` panel on 118 labels, LB >= 0.95; `date_sanity` 100%.
- AC3 integration: a changed moment relabels once; an unchanged one costs $0.

**T4, the `/entitas` section (P1).** `EntityStore.timeline` (one SELECT on `entity_events` joined to `events`), a block in the page, copy in `core/web_copy.py`, the `TIMELINE_ENABLED` switch, angles shown inside a moment, no `| safe`.
- AC1 unit: empty or unbuilt tables hide the block; the switch off hides it; keyset pagination.
- AC2 live: cold p95 < 1 s over 50 requests for a top, a mid and a tail entity, no model call.
- AC3 unit: the block makes no importance claim and lists a moment's angles.

**T5, history run and the live monitor (P1).** `build_timeline.py --history --budget 10` (top 460 entities first, newest first, resumable) and `scripts/monitor_timeline.py` (weekly: 100 production moments graded by the frozen `moment` panel, glm-only verdict reported beside the strict AND, written to `crawl_log` and the Telegram line, sets the switch off at LB < 0.75).
- AC1 unit: the monitor's sampling is seeded and read-only; below 0.75 it turns the switch off and says so.
- AC2 live: the history run stays inside $10, is resumable after a kill, and records row counts and runtime.
- AC3 live: one monitor run on the built table grades 100 moments for <= $0.05.
- AC4 owner: whether the history run starts (a decision, not a check).

**Order and cost.** T1 -> T2 -> T3 -> T4 -> T5; only T2's AC4 and T5 spend model money (about $0.5-1.0 and up to $10). Production nightly judge spend is projected at $0.16 on SYS-252's arm against the $0.50 cap.


## 2026-12-03 (architect): case unit, option A reviewed
**Owner asked:** go with A (freeze the case guide on a fresh draw, hard splices, all members; then swap SYS-260 AC4's rulebook)?
**Verdict:** yes, but A alone measures the wrong side. Purity under the case guide catches over-merge (two cases in one row) and is blind to under-merge (one case in several rows). A formation that never merges scores 100%. The merge judge still asks "same occurrence?" (`event_pair_guide.md`, strict), so it builds happening-level rows. Example: Amran's SPHP rice-mixing case is 3 rows in one week (EXPERIMENTS 2026-12-03).
**A, amended:**
1. Purity under the frozen case guide: hard same-topic splices within 7 days, every member shown, fresh entity draw, LB >= 0.80.
2. Fragmentation: a seeded sample of same-entity row pairs inside the merge bounds (gap <= 72 h, union <= 7 d), stratified by card similarity, graded "is the union one case?" by the same panel. Report the split rate with its interval.
3. Only if fragmentation is material: a case-level pair prompt in the existing moment tree (a new guide file + new cache-key namespace, no schema change), re-formed on the same draw, with purity, fragmentation and $/day.
**Mechanism choice deferred (YAGNI):**
- Prompt swap: no new component, same tables and ids. Costs a cold formation; rows get bigger, so purity is at risk.
- Second stitch level over occurrence rows: keeps happenings for a later "steps inside" view. Needs a parent/case id, plus carry-forward and freeze at two levels.
- Prefer the prompt swap unless purity fails under it.
**Unchanged:** tables, ids, freeze, `SPAN_DAYS`/`GAP_HOURS` (owner: 7 days), the budget scheduler. The guide is versioned by file and by cache-key prefix, so the frozen happening-level verdicts are never reused for case grading.
**Owner asked (2026-12-03): one round instead of two, with GLM instead of DeepSeek?** Architect: yes, as one run on dev B. Dev B is the research draw; SYS-260 AC4 stays the fresh held-out check.
- Arm 1, DeepSeek "same happening?" (today): $0 from cache. It is the fragmentation baseline.
- Arm 2, GLM "same case?": ~$0.15.
- Arm 3, DeepSeek "same case?": ~$0.9. It runs inside the same script only if arm 2 misses the bar.
- Each arm reports purity (case guide, every member shown) and fragmentation (200 same-entity pairs inside the bounds).
- GLM rows are graded by DeepSeek alone, never by GLM.
- Caveat: SYS-271 showed GLM over-merges under the strict rule (35/150 of DeepSeek's "different", purity 0.720 vs 0.785). Under the case rule some of those merges may be right. A ~$0.05 re-grade of SYS-271's GLM rows with the case guide would show it before filing.
**GLM check done (2026-12-03, $0.034, EXPERIMENTS "Are GLM's extra merges the same case?"):** no. Under the case guide GLM scores 164/200 (LB 0.771) and DeepSeek 180/200 (LB 0.860). GLM's extra merges mostly glue different matters that share a topic. GLM is dropped from the research.
**Revised single run (DeepSeek only):**
1. Fragmentation of today's rows ($0 formation, ~$0.05 grading) and case purity with every member shown.
2. The DeepSeek "same case?" arm runs inside the same script only when fragmentation is material (~$0.9-1.2).
Estimate: ~$0.1-0.3, up to ~$1.5.

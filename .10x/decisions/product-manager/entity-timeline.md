# Entity timeline ("Linimasa"): product decisions (PM, 2026-11-24)

Interview with the owner, 2026-11-24. Research: `reports/Entity timeline event salience.md` (notes in `research_notes/Entity timeline event salience/`). Probe: EXPERIMENTS.md 2026-11-24 "Why Sugiono's /entitas page shows no old news".
Builds on `entity-pages.md` (ADR-034). The timeline is a section of `/entitas` (SYS-133).

## Problem
The owner opens a person's or an organisation's `/entitas` page and wants to see **what that entity said and did over time**. The page shows only the latest 20 headlines and a 26-week chart, so a long-serving figure looks as if they only have recent news (owner's example: Sugiono).

The probe found two causes:
- **The archive itself is shallow.** It is news-sitemap driven and really begins ~2026-09 (42k, 93k, 74k articles in Sep, Oct, Nov; ~100-1,000 a month before 2026). Sugiono has ~110 mentions from 2022-12 to 2026-08, then 1,143 since September.
- **The page flattens what exists.** It is a list, not a story.

Sugiono is not fragmented: one entity, 4238, holds 1,254 mentions.

## Who uses it
The owner, alone. There are no accounts and no public release.

## Decisions (owner, 2026-11-24)
1. **The goal:** a timeline of key moments. Each moment is a cluster of the entity's articles over time (temporal event clustering, topic detection and tracking), **not** a list of articles.
2. **Depth: what the archive has.** No backfill in v1. The timeline deepens daily.
3. **Moment display:** date range, a **short generated label** (≤ ~12 words), N articles · M portals, and links (scope B). No per-moment summary.
4. **Coverage:** every person or organisation page with enough central articles. The floor (~20) is set in research. Below it, the page says there is too little news for a timeline.
5. **Membership:** only articles where the entity is **central** (headline or first two paragraphs, the page's existing headline rule).
6. **Worst failure:** **mixed-up moments**, two events in one moment. Purity is the gate. Label faithfulness is a hard bar too (standing rule: no false fact).
7. **Salience scoring (owner asked, research confirmed):** rank and filter moments by independent volume, outlet diversity and velocity relative to the entity's own baseline, plus later refer-back coverage. Salience decides what is shown; it cannot fix a mixed moment.
8. **Order:** research experiment now (offline, alongside the queue). The build ticket is released after SYS-133 passes QA.

PM refinement, not an owner choice: moments and labels are **built nightly, incrementally**, not on first open, so the page keeps SYS-133's < 1 s cold bar (#510).

## Scope B (what v1 includes)
| Part | What | P |
|---|---|---|
| Syndication collapse | Near-duplicate copies become one canonical article (earliest wins). This also gives free must-link pairs for tuning. | P0 |
| Clustering | Per entity, a batch over a time window with four pair signals: MiniLM lead cosine, title TF-IDF without the entity's own names, overlap of the *other* entities, and time. Pairs with no shared co-entity or title keyword are never joined. Average linkage at a strict cut. An LLM "same event?" judges only borderline merges for prolific entities. Never the newsletter's 0.70 cut unchanged. | P0 |
| Salience | `S = ln(1+V) × F_div × F_burst × F_ret`. V = canonical volume, ≤ 3 per outlet. F_div = effective outlets. F_burst = Kleinberg binomial burst against the entity's own 28-day share, s = 2, γ = 1, shrunk baseline. F_ret = later outlets referring back, not applied to clusters too recent to have any. Floors: ≥ 2 outlets (or 1 plus a refer-back), V ≥ 2. Display: ≤ 1 moment per entity per day, top 3 per week plus the entity's 90th percentile, cap ~12 a month. | P0 |
| Label | One LLM label per new or changed moment, nightly, under the existing daily cap. A refused label shows the moment's representative headline instead, never a blank. | P0 |
| Page | A "Linimasa" section on `/entitas`, newest first, back to the archive's start. | P0 |

All numbers above except Kleinberg's s and γ are **proposals**. Each is set by a dev-draw experiment (the report's last table), per ADR-035.

## Success criteria (pre-registered; measured in research on dev draws, then on a fresh seed before the build ticket)
- **Precondition, judge calibration:** the panel flags ≥ 95% of spliced two-event moments and wrongly fails ≤ 3% of pure anchors (kappa reported). Without this the gates are blind or unreachable.
- **Gate 1, moment purity:** both judges say every member reports one event. One-sided 95% Wilson lower bound **≥ 0.90**: n = 100 non-singleton moments with ≤ 5 fails (n = 58 with ≤ 2 for a first look), stratified by entity prominence. "Insufficient information" counts as a fail.
- **Gate 2, label faithfulness:** a script checks every number (by value, as SYS-87 does) and every name in the label against the member articles; then strict-AND judging of support and aboutness. Wilson lower bound **≥ 0.95**: n = 118 with ≤ 2 fails, on the same draw.
- **Gate 3, date sanity** (`live:` script): 100% of moment dates lie within their members' publication span.
- **Reported, not gated:**
  - duplicate-moment rate (each moment against its nearest same-entity neighbour), the v2 gate candidate;
  - article-weighted pairwise precision;
  - share of consecutive moments one day apart (the reference is 0.03);
  - cluster size and singleton share;
  - salient-coverage proxy;
  - salience ablation (V only, +div, +burst, +ret), compared by the panel on paired timelines;
  - LLM cost per night.
- **Use:** the owner opens a timeline at least once a week (server log). Kill rule: a feature unused for 4 weeks is removed.
- No hand checks (ADR-035). No ROUGE, Date-F1, NMI or ARI: they need reference timelines or clusters.

## First experiment (research, before any build ticket)
1. A **purity sweep on the top 20 entities**, where mixing will happen.
2. Build syndication collapse first.
3. Silver pairs:
   - "same event" = syndicated copies;
   - "different event" = same-entity, same-day articles with no shared co-entity.
4. Spliced moments prove the judges can see mixing.
5. Pick the loosest cut whose judged impurity upper bound clears the bar, then check over-splitting.

Salience ablation comes after purity holds. Log everything in EXPERIMENTS.md.

## Not building (v1)
- Per-moment summaries.
- Backfill of old news.
- Alerts or a watchlist.
- Location timelines.
- Timelines in the newsletter or Tanya Berita.
- Moments from passing mentions.
- Hand-editing moments.
- Scoring against Wikipedia or any external timeline.

## Risks
- **Prolific entities mix same-day events.** Prabowo is in ~10% of articles. Embeddings and time alone merge them. Counter: the four-signal score, a strict cut, the LLM on the borderline band, and purity sampled by prominence tier. ENTITIES shows quality sags most for the most-covered entities.
- **Fragmentation is the likelier failure** (published systems over-split 276-873 vs 222 gold clusters). It is reported as the duplicate rate, the v2 gate candidate.
- **Fragmented entities** lose moments until SYS-225's merges. Research on merged entities.
- **Date-mention trap:** counting the "Jakarta, Senin (23/11)" dateline turns refer-back into a publication count. Only count later articles' references, and verify house styles on the store.
- **Thin timelines** from the 3-month archive. The floor hides them, and they grow.
- **No Indonesian benchmark exists.** Public sets (ENTITIES, SemEval-2022 Task 8) are sanity checks only.

## Status
- 2026-11-24: owner aligned on this file. Next: CTO/architect design the research experiment (purity sweep, top 20 entities). Build ticket after SYS-133 PASS. No ticket filed yet.
- 2026-11-24 (later): CTO + architect design done (ADR-036 proposed). Owner: one moment per occurrence; TIMELINE $0.50/day + $10 history. The clustering row of the scope table is superseded by `../architect/entity-timeline.md` (judge decides merges, atoms are complete linkage; the 0.55 average-linkage cut and the 0.45-0.65 band are dropped).

## Tickets (PM, 2026-11-24; owner approved ADR-036)
**Research lane** (filed and released, `status: ready-for-dev`, offline; takes no slot from the SYS-133 lane).

| Ticket | What | Needs |
|---|---|---|
| OPS-57 #515 | Judge panel tasks `event_pair` / `moment` / `moment_label`, constructed anchors | none |
| SYS-236 #516 | Syndication collapse (`core/syndication.py`, datasketch) | none |
| SYS-237 #517 | Branch card + branch-level vetoes (`core/event_card.py`) | none |
| SYS-238 #518 | Atoms + judge-gated merge tree (`core/event_atoms.py`, `core/event_moments.py`) | SYS-237 |
| SYS-239 #519 | Fair-share judge budget + counters | none |
| SYS-242 #524 | Bug (P3, QA of SYS-237): a function word after a number (di, lalu, dan) becomes its unit, false `conflicting_number` veto | none |
| OPS-59 #526 | Bug (P2, QA of OPS-57): `event_pair` can never calibrate (OPS-55 recall counts `undecided` anchors; must count `different`) | none |
| OPS-60 #527 | Bug (P3): the R0 script overwrites the committed frozen dev draw; refuse an existing file (exit 2, both sha256s), `--out` for scratch runs | none |
| SYS-240 #520 | Research R0-R3: draws, syndication rule, encoder AUC, atom cut (<= $1) | OPS-57, SYS-236/237/238, SYS-242, OPS-59, OPS-60 |
| SYS-241 #521 | Research R4-R5: judge, budget replay, dev gates (<= $4) | SYS-240, SYS-239 |

Suggested dev order: OPS-57, SYS-236, SYS-237, SYS-239 (in any order), then SYS-238, SYS-240 and SYS-241.

2026-11-24 (night): SYS-236/237 closed. Owner released SYS-242 #524: it goes in before SYS-240 runs, because R3's atom cut and R4's veto recall loss measure the vetoes it skews. Tonight: OPS-57, SYS-238, SYS-239, SYS-242.

2026-11-25 (PM check): OPS-57, SYS-238, SYS-243 closed. Owner released OPS-59 #526: it goes in before SYS-240, whose AC3 silver pairs need a calibrated `event_pair` judge. Dev order: SYS-242, SYS-239, OPS-59, OPS-60 (any order), then SYS-240, then SYS-241.

2026-11-25 (owner): the dev draw `reports/timeline_eval/dev_entities.json` (sha256 74b89a7e, 06e2abd) is frozen: OPS-57's calibration and SYS-240/241 all use it. Guard, not a date pin (merges/splits change IDs anyway): OPS-60 #527, released. "A" (33102, SYS-235) stays in the dev set and is reported as a known mixed row, not redrawn. Owner kept SYS-232/233/235 unreleased (decide later; still required before the build lane is filed, no bug carryover).

**Build lane** (drafted, **not filed**). Write-ticket rule 8: each build ticket cites SYS-240/241's EXPERIMENTS.md entries, and its gate AC re-checks **fresh test entities**. File after SYS-241 lands and SYS-133 #310 passes QA.
1. Migration `migrate_entity_timeline.sql` (`events`, `event_members`, `event_pair_verdicts`, `entity_events`) + the store, DBT-22.
2. Nightly `scripts/build_timeline.py` after co-mentions:
   - event vectors (EVENT_VEC day files, `encoder.json`);
   - collapse, atoms, tree + judge under the fair share;
   - stable IDs (Hungarian carry-forward, freeze after 3 quiet days, tombstones);
   - one transaction, a `crawl_log` row `task='timeline'`, a Telegram line.
3. Labels: one call per changed non-singleton moment, with the name/number pre-check and the headline fallback.
4. Salience (report 1's formula) + the `entity_events` rebuild + display rules.
5. `/entitas` "Linimasa" section. AC: cold p95 < 1 s.
6. History run, `--history --budget 10`.
7. The gate run on fresh test entities:
   - calibration first;
   - purity LB >= 0.90 (n 100, <= 5 fails);
   - labels LB >= 0.95 (n 118, <= 2 fails);
   - date sanity 100%.

- 2026-11-24 (owner): research lane confirmed released; dev order stays: the current entity-pages lane first (OPS-55, rail rerun, SYS-135, SYS-225, SYS-234, SYS-133 r2), then the timeline tickets.

2026-11-29 (PM + CTO, owner chose round 2 on SYS-249 AC4):
- SYS-249 #534 FAILS on dev but is a valid measurement; it goes to QA as is. Winner (72 h atoms, `evorg2`, cut 0.00): purity 79/100 (LB 0.716), label_support 106/118 (LB 0.843); calibration and date sanity pass. All 21 mixed moments come from judge merges; the atom cut is not the lever.
- Found: the research never applied decision 5 (central articles only). `timeline_eval.load_rows` takes every mention; 9 of 21 impure moments are peripheral. Filed SYS-250 #535 (bug P2).
- Filed SYS-251 #536 (bug P3): the label pre-check refuses ordinary label-initial/Title Case words. Fixing it alone cannot pass the label gate (best case 110/118, LB 0.884); it must land before build step 3 (no bug carryover).
- Filed SYS-252 #537: round 2 = central-only x merge rule {single pass, shared anchor} x cut {0.00, 0.07}, <= $3 eval, same draw and bars. Needs SYS-250 and SYS-251. A panel model is not used as a merge judge (it would grade its own merges).
- Build lane stays unfiled until a dev arm passes and then the held-out gate run passes.

2026-11-29 (later; PM + CTO on SYS-252 #537 AC4, proposed, awaiting owner):
- **Recommended AC4 verdict: iterate (round 3); do not file the held-out gate run.** The winner `central_anchor_c000` has purity 87/100 (LB 0.805). The gate needs about 96/100 on fresh entities. A held-out run now would almost surely fail, and it would use up the fresh draw.
- **What round 2 settled:** label_support passes (117/118), so labels are done. Central-only membership is the gain. The shared-anchor rule and the atom cut are not levers. All 13 mixed moments are judge-approved merges of a *related but different* occurrence of one central story (a follow-up, another party's reaction, a changed decision, a conflicting count, a roundup). 0 of the 13 are peripheral.
- **Root cause found (reading the code, $0):** the merge judge is asked a looser question than the one purity is graded on.
  - `timeline_r4_judge.card_pair_prompt` asks "same occurrence, possibly from different angles on the same days" and gives no rule for what counts as different.
  - The panel grades with `moment_guide.md`, whose `mixed` list names "the same topic, but a different decision, statement, number or date".
  - Both panel judges said mixed on 4 of the 13 cases. On the other 9 they split, and in 7 of those 9 it is the same model as the merge judge (deepseek-v4-flash) that says mixed. The merge prompt does not include `event_pair_guide.md`, which already has the strict rules.
- **Round 3 proposal (SYS-254, <= $3 eval, same R0 draw, same 5 bars, central-only, 72 h atoms, evorg2, cut 0.07 for cost):**
  - arm A, rubric parity: the merge prompt carries `event_pair_guide.md`'s rules verbatim;
  - arm B, parity plus an edge check: a merge also needs `same` against the target moment's most distant member (by time, then by cosine), not only its medoid card. 8 of the 13 failures are moments of 5 or more atoms, where the medoid card hides the drifted member;
  - also reported: the R4 silver recall of the strict prompt (the over-split cost) and the duplicate-moment rate. Both are reported, not gated.
- **Why strict, not a redefinition:** the guide's "reactions are angles" and "a different statement is mixed" overlap. A strict merge judge stays out of that overlap. Its failure is over-splitting, which the owner tolerates. Rewording the frozen guide after seeing failures would move the bar.
- **If round 3 also fails:** the CTO review point applies, and the owner reconsiders the moment unit before round 4. The options are a "story" unit with a new frozen guide, re-calibration and a fresh draw, or Linimasa v0 with no LLM merges (syndication groups + salience).
- **Owner, 2026-11-29: option A chosen** (answer posted on #537). Filed **SYS-254 #541** (`status: ready-for-dev`): strict merge prompt x worst-pair edge check (the pair with the largest cosine distance, one atom from each branch, is judged too), cut 0.07, `timeline_r7_search.py`, <= $3 eval. AC5 (owner): pass, then the held-out gate run; fail, then the moment unit is reconsidered before any round 4.

2026-11-29 (night; PM + CTO + architect after SYS-254, deep research; owner aligned):
- **SYS-254 #541 FAILS** (ready-for-qa):
  - strict prompt 83/100; strict + worst-pair edge check 87/100 (LB 0.805);
  - labels 115/118, now a FAIL; calibration and date sanity PASS;
  - 4 of the 13 failures are single e5 atoms no judge saw;
  - in 11 of 13, the judges' own reasons name a conflicting date, number, actor/branch or decision.
- **First-principles finding** (`reports/Entity timeline moment purity rethink.md`):
  - **The unit is the problem, not the tuning.** A moment is built by similarity plus a judge, but graded on "one act".
  - **The bar is beyond published results:** no published system reaches ~95% cluster purity under a definition this strict (best CDEC B3 precision 75-88; human pairwise ~87%).
  - **The precedent near the bar narrows the unit:** Story Forest (0.96) keeps events narrow and puts follow-ups in linked nodes.
  - **The gate keeps its meaning.** The cut is 95/100 (z 1.645); "96" in earlier notes was wrong.
  - **But the gate has blind spots:**
    - the panel's false-fail rate on real multi-angle pure moments is unmeasured (judge kappa on real moments 0.44-0.74, against 0.95-1.0 on anchors);
    - the rubric has a grey zone: same-day reactions are "pure", but "a different statement" is "mixed";
    - the builder and the grader share a model (deepseek merges and grades).
- **Owner decision (SYS-254 AC5, 2026-11-29): option "Frame unit + E1/E2".**
  - **A core moment = one actor's one act on one stated date.** This amends the 2026-11-24 granularity decision ("angles of one scandal on the same days = one moment") into "core act + linked angles".
  - **Event frames:** the LLM reads each article once into a frame (actor with office/branch, action type, resolved event date + kind, key numbers bound to their measure, roundup flag).
  - **Code refuses any member pair with a conflicting stated slot,** inside atoms and across merges. A missing slot keeps the article single.
  - **Linked rows:** reactions and follow-ups become linked rows ("Tanggapan" / "Lanjutan") that the core does not count. Purity is claimed for the core only.
  - **Frozen:** bars and guides.
- **Filed (`status: ready-for-dev`):**
  - **SYS-255 #542 (E1):** frames on SYS-254's 100 sampled moments. KEEP if >= 9/13 mixed and <= 15/87 pure are frame-split. <= $1.
  - **OPS-63 #543 (E2):** the panel's false-fail rate on 200 script-verified pure multi-outlet anchors (shared >= 12-token quote, same day, MinHash < 0.8). <= $1.
    - AC5: an AND upper bound <= 0.02 keeps n=100.
    - Otherwise the owner picks a pre-registered n (e.g. 400, pass at 370) or split adjudication.
  - The two are independent; either order.
- **Next if E1 = KEEP:** a dev re-formation arm (frame cannot-links + linked rows), then a fresh-draw confirmation. Any pass on the tuned R0 draw is confirmed on fresh entities first.
- **If E1 = KILL:** floor v0, a headline timeline with syndication-only grouping (thin: 2.1% of articles group).
- **Build-lane impact (when filed):**
  - frame fields on the per-article extraction call, as its own ticket and cost line (~+$0.05-0.10/day, estimate);
  - TIMELINE judge spend falls;
  - the page gains linked rows.

## 2026-11-29 (late night): SYS-255 E1 = KILL for the v1 rule; owner chose option B
**Problem (unchanged):** a person's or organisation's `/entitas` page shows the latest 20 headlines, so a long-serving figure looks as if they have no history. The owner wants key moments with no mixed-up events.

**What E1 showed.** The v1 frame rule splits 12/13 mixed and 74/87 pure moments (bar: >= 9/13 and <= 15/87). A $0 recount: 68% of pairs inside pure moments conflict (74% for pure 2-article moments), no slot alone clears both bars, any-pair splitting grows with moment size, and the numeric veto never fires on mixed pairs (EXPERIMENTS.md, SYS-255). The frame idea sees the failures but the rule is brittle, so frames are not yet a usable veto.

**Owner decision (SYS-255 AC5, 2026-11-29): option B** (rule killed, feature continues, bars unchanged):
1. a floor timeline as the interim page (central, salience-ranked headline rows; syndication groups as the only multi-article rows), priced first by **E3**;
2. **E2** (OPS-63) as planned;
3. one bounded redesign, **E1b**, on a fresh draw, with a stop: KILL ends the frame unit and the owner chooses the floor alone or the story unit (option C: parent story, dated developments).

**Success criteria (pre-registered; design in `../architect/entity-timeline.md`, "2026-11-29 (late night)").**
- E3: the frozen `moment` panel's purity of the floor's multi-article rows, one-sided Wilson 95% LB >= 0.90 (UNDERPOWERED below 58 rows), plus the share of central articles that land in a multi-article row.
- E1b, per arm {any-pair, consensus} on 200 non-singleton moments of a fresh draw: mixed frame-split LB >= 0.50 **and** pure frame-split UB <= 0.20. These two are PM proposals that mirror E1's 9/13 and 15/87 at the conservative end of an interval. The owner may veto them before SYS-258 starts.
- Product (floor v0, once built): unchanged: opened at least once a week; kill rule at 4 weeks of non-use.

**User stories.**
- As the owner, I want a person's page to show dated rows back to the archive's start, so a long-serving figure no longer looks new.
- As the owner, I want a grouped row only where every article reports one occurrence, so I never read a mixed-up row.

**Not building.** A fourth merge-prompt round; frames as judge input; any loosened bar or re-scored dev A; backfill; per-moment summaries; the frame-keyed build lane before E1b and a held-out gate run pass.

**Risks.** The floor may be nearly a headline list (2.1% of articles are syndicated); dev B's cold formation is ~2.5 h and ~9.5 GB; with ~26 expected mixed moments the mixed bound is wide; two arms on one sample carry about 10% family-wise false-pass risk (the held-out gate run decides).

**Tickets (filed and released, `status: ready-for-dev`).**

| Ticket | What | Needs | Cap |
|---|---|---|---|
| SYS-256 #544 | E3: price the floor (script `timeline_r9_floor.py`) | none | $0.25 |
| SYS-257 #545 | Dev draw B: `--seed`, `--exclude-draw` on `timeline_r0_draws.py` | none | $0 |
| SYS-258 #546 | E1b: frame rule v2 on dev B (script `timeline_r10_frames_v2.py`) | SYS-257 | $1.50 |
| OPS-63 #543 | E2: the panel's false-fail rate (already filed) | none | $1.00 |

Suggested dev order: SYS-257 and SYS-256 and OPS-63 (any order), then SYS-258.

**Build lane (drafted, not filed).** New draft 0: the floor v0 section (events store without the judge steps, `scripts/build_timeline.py`, a "Linimasa" block on `/entitas`); filed after SYS-256's EXPERIMENTS entry exists and SYS-133 passes QA (write-ticket rule 8). The frame-keyed arm waits for E1b and a held-out gate run.

## 2026-11-29 (night, after QA): owner answered OPS-63 AC5 and SYS-256 AC4
**QA state:** SYS-253, SYS-254, SYS-257 PASS and closed; OPS-63 #543 held on AC5, SYS-256 #544 held on AC4 (both owner ACs, everything else passes).

**Owner decision (2026-11-29): both recommendations confirmed.**
1. **SYS-256 AC4: release the floor build ticket.** The floor's grouped rows are pure (93/94, Wilson LB 0.954 >= 0.90). Accepted with the caveat that the floor is a headline list: 97.7% of central articles are single-article rows, only 2.3% sit in a multi-article row. The build ticket is filed after SYS-133 passes QA (write-ticket rule 8), so "released" means unblocked, not filed.
2. **OPS-63 AC5: the n=100 gate does not stay.** The AND upper bound is 0.125 (point 0.093) against 0.02. Pre-registered for the next gate run, before any data is seen:
   - **n = 400 moments, pass at >= 370** (Wilson 95% LB ~0.90, so the bar keeps its meaning);
   - **curtailed grading:** grade in batches of 100 and stop with FAIL at the 31st failure (370 can no longer be reached). There is no early pass. The outcome equals the full n=400 test, only cheaper for failing methods;
   - the gate draw must supply >= 400 non-singleton moments, else more entities, not fewer graded moments. Not yet checked against the held-out draw (kept unspent);
   - the grading spend is ~$0.05 for 400 moments (OPS-63: $0.04 for 300 anchors); formation, not grading, is the cost that scales.
3. **Caveat recorded with the rule:** the 4.2% split false-fail is the optimistic reading (16 of the 28 failures are both-judges-fail on anchors that were probably not one occurrence). If the true rate is nearer 9%, n=400 fails good methods. If the next gate run misses by a hair, re-measure the false-fail rate on a cleaner anchor set (OPS-53 panel, no hand labelling) before blaming the method.

**Not changed:** the 5 frozen bars, the guides, the panel's models and strict AND. The n/cut for the label gate (n 118) is untouched.

## 2026-11-30: SYS-258 E1b = KILL (dev result; QA and the owner's AC5 still to come)
**Result (dev run 3, `reports/timeline_eval/r10_frames_v2_dev_b.json`, EXPERIMENTS.md 2026-11-30):** on dev B's 200 moments (25 mixed, 175 pure) both arms fail the pre-registered pure bar. any-pair: mixed 24/25 (LB 0.839), pure 110/175 (UB 0.686). consensus: mixed 23/25 (LB 0.785), pure 106/175 (UB 0.664). Bar: pure UB <= 0.20. Dev A (report only) repeats it: 57/87 and 56/87 pure split.

**PM verdict: the frame unit ends, as pre-registered.** Two draws and two rule families give one pattern: frames see the mixed moments and split the pure ones at the same strength. That is the stop the owner set, so there is no round 2 of E1b and no frame-keyed build lane (`article_frames`, `event_links`, extra extraction fields stay unfiled, saving the ~$0.05-0.10/day estimate). Not changed: the bars, the panel, the floor.

**What the owner now chooses (SYS-258 AC5): floor alone, or the story unit.** PM recommendation: **floor v0 now, story unit as one bounded research experiment, in that order.**
- **Floor v0** is already unblocked (SYS-256 AC4: grouped rows pure 93/94, LB 0.954). It is honest but thin: 97.7% of central articles are single-article rows. It is the interim page, filed after SYS-133 passes QA.
- **Story unit (option C)** is a different claim than "one occurrence": a parent story with dated developments under it. The occurrence-level purity that every round failed (and the frames split on actor, action and date) is the thing a story row does not assert; the owner's own 2026-11-24 granularity ("angles of one scandal on the same days = one moment") was already story-shaped. Untested: whether the panel agrees articles under a parent are the same story. So it needs a pre-registered bar, measured on the OPS-53 panel on a fresh draw (dev A and dev B are both used) before any build ticket (ADR-035: no hand checks).
- **Before designing it, a $0 recount** on the cached v2 frames (as PM did after E1): how many of the 110 split pure moments conflict only on actor or date, i.e. are "one story, several angles/dates"? That says whether the story unit would absorb the false splits, and it is not examined yet.
- **Not recommended:** a third frame variant (fits the same data a third time), loosening the bars, or dropping the feature (the owner's rule 11-23: a required feature goes on; the floor ships either way).

**Success criteria for the story-unit experiment (proposal, owner may veto):** the panel's same-story purity of the rows' parent groups, one-sided Wilson 95% LB >= 0.90 on >= 200 groups of a fresh draw, plus the share of central articles that land in a multi-article row (the floor's 2.3% is the number to beat). Product bar unchanged: opened weekly, kill rule at 4 weeks of non-use.

**Risks.** A same-story bar is easier to pass than an occurrence bar, so it can pass by being vague (a parent of "BCA" news is not a timeline); the experiment must also report rows per entity-month and mean span. The SYS-254/258 cold judge has a same-key race that shifted the dev B sample between runs (SYS-258 EXPERIMENTS note); harmless to this verdict, to fix before the next cold run.

## 2026-11-30 (later): owner chose floor v0 now + a bounded story-unit experiment (SYS-258 AC5)
**Owner decision:** "let's try the second" = floor alone is not enough: ship the floor, and run one research experiment on the story unit (parent story, dated developments under it). The frame unit is closed.

**$0 recount done** (EXPERIMENTS.md 2026-11-30, `timeline_r10_recount.py`): the actor slot touches 85/110 split pure moments but explains only 30/110 alone, and the same slots conflict on the mixed moments. So frames give no grouping rule for a story unit; the experiment must judge "one story" directly, with the panel.

**Correction to my earlier note:** I suggested reusing the arcs thread finder. Its own docstring (`core/thread_finder.py`, EXPERIMENTS 2026-10-13) says no cosine floor separates "the same thread" from "a similar topic", and `story_grouping.py` says neither vectors nor headline words recognise one story across angles, an LLM reading headlines did. So membership is a judge decision, not a vector cut; the finder is at most a candidate source.

**Experiment E4 (PM scope; design is the architect's and CTO's, not filed yet).**
- **Question:** can a parent-story row with dated developments under it reach panel purity of "these articles tell one story" at LB >= 0.90, while grouping many more central articles than the floor's 2.3%?
- **Success criteria (proposal; the owner may veto):**
  1. same-story panel purity of the groups, one-sided Wilson 95% LB >= 0.90 on >= 200 groups of a fresh draw (dev A and B are used; the held-out draw stays unspent);
  2. share of central articles in a multi-article group reported against the floor's 2.3%, plus rows per entity-month and median span in days, so a vague parent ("BCA news") cannot pass by being vague (a group must also keep its dated developments distinct: no two developments of one date and one actor);
  3. spend <= $2 `eval:`; production cap unchanged.
- **Needs a new panel task.** The frozen panel has `moment` (pure/mixed, one occurrence) and `event_pair`, not "same story". A `story` task needs its guide and a calibration without hand checks (ADR-035, OPS-54's kappa floor and negatives), so the first ticket may be the task and its calibration, before any grouping method.
- **Not building:** frame fields on extraction, `article_frames`, `event_links`, any change to the production extraction call, or the held-out gate run before a dev pass.
- **Priority:** floor v0 build P1 (after SYS-133 passes QA, rule 8); E4 P2 research. Review point: E4's pass/fail goes to the owner; a fail ends the story unit and the floor stays the page.

**User stories.**
- As the owner, I want a person's page to show a story with its dated developments, so a long-serving figure's history reads as stories, not as 20 headlines.
- As the owner, I want a group shown only when its articles are one story by a calibrated judge, so I never read a mixed-up row.

## 2026-11-30 (evening): SYS-258 passed QA; the floor v0 gate is cleared, tickets wait for two designs
**QA state:** SYS-258 #546 PASS and closed (`6dcaed4`); SYS-133 #310 closed, so write-ticket rule 8 no longer blocks the floor build ticket. SYS-256 has its EXPERIMENTS entry.

**What blocks filing now is design, not the gate.** The architect's draft 0 is one line ("floor v0 `Linimasa` rows ... reuses the planned `events` store"). A ticket needs numbered ACs QA can check, so these are open, and each belongs to the architect:
1. **Salience and cut.** A top entity has ~210 floor rows a month, a tail entity ~9. "Newest 20" is today's problem, so the page must rank and filter. No `moment_salience.py` exists; `reports/Entity timeline event salience.md` has the formula. Which part ships in v0 (outlet count and log of copies only, or the full burst term)?
2. **Storage and the request path.** `/entitas` cold p95 < 1 s (#510) allows no clustering or LLM at request time. A nightly build into a thin table (the `entity_comentions` pattern) or the full `events` store the later arms would reuse?
3. **The page.** Where the Linimasa block sits next to the headline list, how many rows by default, how a copy group shows its N articles and M portals.
4. **The live purity check.** SYS-256 measured the floor on the dev window (93/94 multi-article rows pure, LB 0.954). The build ticket needs a `live:` check on the production rows with the panel (UNDERPOWERED below 58 multi rows), not an `owner` AC.

**PM requirements for floor v0 (proposal, goes into the ticket's ACs once designed):**
- Entities with >= ~20 central articles get a Linimasa: dated rows newest first, back to the archive's start, each the canonical headline with N articles and M portals; a long-serving figure no longer looks new.
- A multi-article row is a syndication copy group only (earliest canonical, MinHash >= 0.8 within +-24 h, after `evorg2`); no judge, no label, no LLM call anywhere in v0, so the nightly cost is $0.
- Cold p95 < 1 s on /entitas, measured by a script.
- Multi-article row purity on production: Wilson LB >= 0.90 by the frozen `moment` panel, same bar as SYS-256.
- Product measure unchanged: opened at least once a week; kill rule at 4 weeks of non-use.
- Out of scope: frames, judges, labels, story groups, per-moment summaries, backfill beyond what the nightly build reads.
- **Honest limit to tell the owner on delivery:** 97.7% of central articles are single-article rows, so v0 is a ranked headline history with copy groups, not a moments page. It is shipped because it is pure and free, not because it solves the "key moments" ask; E4 is the attempt at that.

**Order:** (1) architect designs floor v0 (small) and PM files it P1; (2) architect + CTO design E4 (the `story` panel task and its calibration first) and PM files it P2; the two are independent.

## 2026-11-30 (night): build lane filed (SYS-259..263)

**Asked:** "do we still have the ADR-036 tickets that haven't run yet?" **Answer:** no unrun build tickets existed. The research lane (OPS-57, SYS-236..241, SYS-249..258) is all QA-passed except one loose end (below); the build lane had only been outlined (architect, 2026-11-30 night), never filed. Nothing had to be closed or reused; the five tickets are new.

**Filed, in order (each needs the one before QA-passed; only T1 is `status: ready-for-dev`):**
| Ticket | Issue | Scope | ACs |
|---|---|---|---|
| SYS-259 | #549 | nightly vectors, `entity_central` parity, four tables, syndication, atoms (no LLM) | unit, live parity 30/30, integration, run: 3 |
| SYS-260 | #550 | pair judge with per-key lock, moment tree, stable ids; ship bar: strict-AND LB >= 0.80 on 200 fresh moments, <= $1 | unit x2, integration, live |
| SYS-261 | #551 | labels with by-value pre-check, salience, `entity_events`; label LB >= 0.95, `date_sanity` 100% | unit, live, integration |
| SYS-262 | #552 | `/entitas` section behind `TIMELINE_ENABLED`, `timeline_off.flag`; cold p95 < 1 s | unit x2, live |
| SYS-263 | #553 | $10 history run, weekly monitor, off switch at LB < 0.75; owner reads the SumoPod balance first | unit, live x2, owner, run: 2 |

**Corrections to the architect's outline, found while filing:** `core/timeline_budget.py` (SYS-239's fair-share scheduler) already exists, so SYS-260 reuses it instead of building one. The off switch needed a concrete observable: a file `timeline_off.flag` that the monitor writes and the page reads (SYS-262/263); the architect may relocate it by an ADR note.

**Open items for the architect, not blocking SYS-259:**
1. SYS-262 AC3 (cold p95 on 10 top, 10 mid, 10 tail entities that have moments) cannot pass before the history run fills them. The ticket lets QA hold that AC (HELD is an allowed verdict), but the cleaner order may be history run before the page's live check.
2. SYS-260 AC4 measures SYS-252's arm on dev B, which SYS-258 already used for SYS-254's arm; the moment sample uses a new seed (20261202). If the architect wants a third, untouched draw, that is a new `timeline_r0_draws.py` run.

**Loose end:** #542 (SYS-255) is still labelled `status: ready-for-qa`, ledger `in-qa` round 0, although its AC5 was settled by the owner (option B) and SYS-258 passed QA. It needs a QA round or an owner close; it is not a build blocker.


## 2026-11-30 (PM status check after SYS-259 QA round 1): SYS-260 released early (owner)

**State:** SYS-259 #549 QA round 1 = HELD (AC4): AC1-AC3 pass (Verify 16, unit 4993, integration 277, parity 30/30, 13/13 mutants); AC4 needs 3 nightly `task='timeline'` rows. Production has no `events` table (`migrate.py --dry-run`: 1 pending, `migrate_entity_timeline.sql`), so the nightly runner reports "timeline FAILED" and exits 1 every night until it is applied. Dev queue was empty; QA queue 4 (SYS-259 held, SYS-255, SYS-247, SYS-135 held).

**Options put to the owner:** (A) migrate tonight + release SYS-260 now; (B) migrate + wait strictly ~3 nights on filler (SRC-66, QA of SYS-255/247); (C) unhook the job from the nightly runner, pause the lane; (D) switch to ticker-news T1.

**Owner chose A.**
- Owner backs up (`scripts/backup_db.py`) and runs `scripts/migrate.py` on `newsaggregator` tonight; the 3 nights count from the first night after that (earliest 2026-12-03).
- SYS-260 #550 `status: ready-for-dev` now. The "needs SYS-259 QA-passed" rule is waived for **starting** dev only. A SYS-259 night defect is fixed first and SYS-260 rebases on it.
- SYS-261..263 keep the strict order (each after the one before is QA-passed).

**Why:** SYS-260 depends on SYS-259's tables, atoms and vectors, all of which QA verified with killed mutants. AC4 adds operational evidence (it runs nightly, writes its row, makes no model call), and SYS-260's code does not depend on it. Waiting would idle dev ~3 days on the lane the owner put first.

**Risks to watch:** e5-large (2.2 GB) loads in a nightly subprocess after extraction (memory). The 3-day window is ~5,970 central articles, 54 s MinHash. If night 1 fails, read `crawl_log task='timeline'` `error_msg` first.

**Success for this step:** by 2026-12-03, 3 consecutive `completed` timeline rows with `articles= groups= atoms= runtime_s=` and 0 `timeline:` usage rows, giving SYS-259 PASS; SYS-260 ready-for-qa with AC4 (strict-AND LB >= 0.80 on 200 dev-B moments, <= $1).


## 2026-11-30 (evening): dev queue while SYS-259 AC4 is HELD

**Asked:** are there tickets for dev while SYS-259 waits for 3 nights? **Answer:** yes; ready-for-qa is 3 of 6.
**Owner:** skips SYS-260 #550 (stays `ready-for-dev`, unstarted), approves the rest.
**Dev order:** SYS-235 defect #539 (blocker) -> SYS-264 #554 -> SRC-66 #547 -> OPS-62 #538. SRC-66 matters later for ticker-news timestamps.
**Left alone:** SYS-261..263 (strict order), DBT-87 (venv upgrade mid-lane), the arc/NLI research tickets.
**Consequence:** the timeline lane idles until SYS-259 passes (earliest 2026-12-03) unless the owner releases SYS-260 later.


## 2026-12-01 (PM): SYS-260 AC4 FAIL (161/200, LB 0.755) -> owner chose a moment-size cap, measured first (SYS-266 #558)

**Problem:** the arm formed cold on dev B is ~0.81 pure, not 0.87, and the judge stopped at its $0.90 cap (6,714 calls, formation incomplete, so finishing would add merges). Purity falls with size: 2 articles 78/83, 3-4 39/50, 5-9 28/40, 10+ 16/27. Single-entity moments are 0.82, so corpus-level formation is not the cause.
**$0 re-score of the same graded sample (after the fact, not a result):** <= 2: 78/83 LB 0.881; <= 4: 117/133 LB 0.826; <= 6: 134/153 LB 0.825; <= 9: 145/173 LB 0.787. The knee is at 4. Articles in moments <= 4 are 25% of the sampled article mass (floor v0: 2.3% of central articles in a multi-article row).
**Options put to the owner:** cap 4 (recommended), pairs only (cap 2), re-tune the judge (two rounds already gained nothing), lower the bar to 0.75 (breaks "never lower a required bar").
**Owner chose:** cap 4.
**Filed:** SYS-266 #558 (`status: ready-for-dev`, research, P1): caps 4 (gating) / 3 / 6 (sensitivity) on dev B with seed 20261203; AC2 bar LB >= 0.80, <= $1.00 for all arms, `eval:` usage; AC4 owner decides the SYS-260 amendment. SYS-260 stays in dev; comment on #550; SYS-261..263 stay behind it.
**Success:** AC2 passes -> owner amends SYS-260's Out of scope and AC4 (cap in the arm's rules, fresh-seed re-check) -> SYS-260 to QA. AC2 fails -> next lever named by the owner (pairs only is the fallback: LB 0.881, thin).
**Risks:** (1) the cap is picked from the same dev-B sample it was scored on, so SYS-260's re-check needs a fresh seed; (2) capped formation changes the moments, so 0.826 may not carry over; (3) the page will show a big story as several small rows: a linked-row display is a later decision; (4) live runs peak near 9.5 GB and the memory reaper can kill them.
**Not done:** the rising-entities build ticket (ADR-039, SYS-265 passed) waits; next free id is SYS-267.

## 2026-12-01 (evening): SYS-268 closed; SYS-269 is the live lever
**Closed:** SYS-268 #560 QA PASS (e7ffb37). The owner answered AC3 by filing SYS-269 #561: a one-call event-mention extractor per article (gate 1 of 2). SYS-268's own verdict flipped between runs (9/12 vs 5/12, 8/12 vs 6/12, 10/12 vs 7/12): direction only.
**Chain:** SYS-255 (one frame per article, killed: over-split) -> SYS-260 (whole-article moments, ship bar LB >= 0.80, FAIL 0.755) -> SYS-266 (cap 4, FAIL 0.766; cap 3 87/100 not graded at 200) -> SYS-268 (bridging diagnostic) -> SYS-269 (mention extractor, in dev) -> SYS-270 (mention-level formation + purity, filed only if SYS-269 AC4 says go).
**Risk for SYS-270 (PM):** grouping by the model's primary occurrence would split 6-7/12 pure moments (EXPERIMENTS 2026-12-01, $0 re-score), the SYS-255 failure. SYS-270 needs an AC that pure moments stay whole (outlets per event), not only purity.
**Open option (not decided):** cap 3 graded at 200 on a fresh seed (~$0.03, formation cached) as the cheapest way past SYS-260's bar, in parallel with SYS-269. Offered to the owner, not filed.

## 2026-12-02: SYS-270 AC5 answered (owner), cost route filed
**Decision (owner):** pass SYS-270 if SYS-271 brings the daily budget below the threshold ($0.50 a day with the extractor). Condition not yet met; SYS-270 stays HELD (AC5).
**Why:** SYS-270's mention-level moments came out OVER ($0.91 a day: extractor $0.18 + pair judge $0.73) and INCONCLUSIVE on purity (pooled 43/63 = 0.683, mixed groups 16/30). Cost is the stated blocker.
**Filed:** SYS-271 #565 (glm-5.3-flash as the pair judge, ~10x cheaper on paper, never measured as a pair judge; AC3 requires DeepSeek-alone purity because GLM would grade its own moments). SYS-272 #566 (local pair classifier in front of the judge, only if 271 leaves it OVER or the history backfill is scheduled).
**Owner confirmed (2026-12-02):** "indeed without decreasing the quality". The condition is budget below the threshold and no quality loss.
**Open for the owner (quality reference):** SYS-271 AC3 is an absolute bar (purity LB >= 0.80, strict-AND and DeepSeek-alone). DeepSeek itself missed 0.80 at article level (SYS-260: LB 0.755) and scored 0.683 on SYS-270's mention-level groups, so "no loss" and "LB >= 0.80" are different tests. PM recommends a paired arm: the same 200 dev B moments formed with DeepSeek, GLM's purity not below it (one-sided 95% paired bound), kept next to the absolute bar.
**Owner decided (2026-12-02, "okay, ganti"):** SYS-271 #565 AC3 now has a paired arm (the same 200 dev B moments formed with DeepSeek; GLM's purity not below it, one-sided 95% bound <= 0.05) kept next to the absolute bars (LB >= 0.80, strict-AND and DeepSeek-alone); AC1 spend cap $0.50 -> $0.75 for that arm. PM risk: DeepSeek missed 0.80 at article level, so the absolute bar may fail even for an equal GLM; the owner can relax it to reported-only.

## 2026-12-02 (PM): what is "one event"? Owner restated the goal; unit question open
**Owner:** "Event apa saja mengenai Entitas A, diurutkan berdasarkan waktunya, dan di-grouping berdasarkan kesamaan event (bukan kesamaan keseluruhan artikel)." Examples: SMA Nasional Malang = probably 1 event (the bullying); Sugiono = many events (mostly answering as foreign minister), the last perhaps "named VP candidate".
**Already true:** many rows per entity, newest by date, and the merge judge asks "same occurrence?" on headline + lead + facts, not article similarity (embeddings only propose candidates). $0 replay on dev B: Amran 194 rows, Polresta Cilacap 8 (EXPERIMENTS 2026-12-02 "Linimasa unit check").
**Gap found:** the purity guide (`data/timeline_eval/moment_guide.md`) and the owner's 11-29 frame decision use a single-occurrence unit: a follow-up on another day is a different moment and grouping it is "mixed". The owner's Malang example reads as a case/storyline unit (incident, police exam, suspects named = one row). Amran's food-mafia storyline is 19 rows under the current unit.
**Open question to the owner:** occurrence rows (current), storyline rows (one row per case, happenings inside), or occurrence rows grouped under a storyline heading. Requirements, the purity guide and the cost route all wait on the answer.
**Measured the same day (EXPERIMENTS 2026-12-02 "Case guide check", $0.15 total):** under a draft case guide the article-level arm reads 186/200 (LB 0.894) on SYS-260's rows and 187/200 (LB 0.900) on 200 fresh dev B rows; the case guide catches 98/100 cross-case splices (the 2 passes are one case) and calls 7/100 pure copy groups mixed. The strict guide reads 172/200 (LB 0.815) on the fresh rows, so the strict-unit picture is draw-sensitive. Still open for the owner: unit B or C, then a held-out entity draw and a ticket that swaps the purity guide (an AC change to the timeline lane, owner-approved).

## 2026-12-03 (PM): owner proposes a p80 day limit for "when is a case finished"
**Owner:** the open issue is "the case limitation": we do not know when a case is finished. Proposal: a hard n-day limit, n = p80 of real case length.
**Found ($0, EXPERIMENTS 2026-12-03):** the limit already exists: `SPAN_DAYS = 7`, `GAP_HOURS = 72`, `FREEZE_DAYS = 3` (ADR-036). Every formed dev B row spans <= 7.0 d, so the case-unit numbers (LB 0.894 / 0.900) already include it. Its p80 cannot be read from formed rows (circular).
**PM view:** a total-span cap splits exactly the long, important stories (Sugiono -> cawapres, a trial weeks later) and does so in the middle of busy coverage. A quiet-gap rule ("finished = no news for g days") matches "finished" better. The p80 of real case length needs one measurement across the 7-day cut: "same case?" asked of each entity's consecutive rows (case guide, est. ~$0.10-0.30 on dev B).
**Product shape it points to:** rows are formed as today (7 days, cheap, measured), and consecutive rows of the same case are linked as one storyline afterwards (one judge call per new row against the entity's recent rows). Waiting on the owner: run the measurement?
**Owner decided (2026-12-03): "7 days is fine."** A row is one case, cut at the existing limits (`SPAN_DAYS = 7`, `GAP_HOURS = 72`, `FREEZE_DAYS = 3`). A case longer than 7 days shows as several consecutive rows. There is no storyline-linking step in v1 and no cross-row measurement. Formation code does not change.
**Consequence:** the purity rulebook should grade "one case" (`moment_case_guide.md`), not "one happening" (`moment_guide.md`). That is an AC change to SYS-260 AC4 and needs the owner's approval. The mention-level route (SYS-269/270/271/272) and SYS-266's cap are only needed under the happening unit. Hold them; do not close them until the case unit passes a held-out check.
**Next (PM recommendation, awaiting owner):** first one research ticket to freeze the case guide:
1. harder same-topic splices (same entity, same kind of incident, within 7 days), not only easy ones;
2. the judges see every article of a row, not just the first 8;
3. a fresh entity draw, not dev B.
Then amend SYS-260 AC4 to grade with the frozen case guide on a fresh seed (LB >= 0.80, unchanged bar).
**Ticket triage under option A (PM, 2026-12-03, not yet approved by the owner):**
- **Obsolete:**
  - SYS-266 #558: a size cap would split cases.
  - SYS-270 #562: mention-level moments are the happening unit.
  - SYS-272 #566: its condition (cost OVER) is gone at about $0.12-0.23 a day.
- **Finished; the answer stands:** SYS-271 #565. GLM fails as a pair judge, so stay on DeepSeek. Close after QA.
- **Amend:**
  - SYS-260 #550 AC4 + Out of scope: case guide instead of `moment_guide`.
  - SYS-263 #553: the monitor grades with the same guide.
  - SYS-261 #551's display rules (<= 1 a day, top 3 a week, <= 12 a month) may hide cases the owner wants listed; that is a question for the owner.
- **Unchanged:** SYS-259 #549, SYS-262 #552, DBT-88 #576 (more relevant now: no size cap).
- **Closed already:** SYS-255, SYS-269.
**Filed (2026-12-03):**
- SYS-273 #578 (`ready-for-dev`): the one-run case-unit research on dev B, <= $1.50.
- Obsolete notes for QA on #558, #562 and #566 (comments + ledgers).
- SYS-271 AC5 = stay on DeepSeek.
- SYS-259 stays (foundation). It is blocked by #577 (the nightly job calls the paid judge from in-dev SYS-260). PM recommends the judge be opt-in until SYS-260 is released.

## 2026-12-03 (later, PM): next dev ticket
- #577 fixed (1bc5bc3, judge opt-in); DBT-88 #576 PASS/closed; SYS-259 HELD on AC4 (3 clean nights from the 12-03 nightly).
- **Dev next: SYS-273 #578.** It is the only released ticket, it sits on the P1 lane's critical path (SYS-260 AC4 cannot be amended, and SYS-261..263 cannot start, until its AC5), and its spend is small (<= $1.50).
- Guardrails: never run it across the 21:00 nightly (protect SYS-259's 3-night count); confirm SumoPod headroom first.
- Second lane, only if the owner releases it: SRC-72 #570 (P2 bug; no bug carryover). SRC-73/74 widening stays behind it.

## 2026-12-06 (owner): SYS-289 released
- **Released (owner, 2026-12-06):** **SYS-289 #600** (`status: ready-for-dev`, ledger `tickets/SYS-289.md`). Dev #2 after `OPS-66` #601 clears the `ready-for-qa` cap.
- **Guardrails:** research only (`<= $2.00` `eval:`, check SumoPod balance first, no panel run across the 21:00 WIB nightly, never overwrite an existing draw file unless `--out` is passed).

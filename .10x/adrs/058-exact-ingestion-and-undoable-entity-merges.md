# ADR-058: Entities are linked by exact keys at ingestion and merged by strict rules through an undoable ledger, never by similarity

**Status:** Phase 0 accepted (owner, item 163 e3283, 2026-12-29); Phases 1-3 are design only, and each needs its own owner go and its own tickets · **Tickets:** SYS-388 (ingestion, this ADR) → SYS-389 (merge and undo) → SYS-390 (redirect) · **Related:** ADR-009 (entity links), ADR-031 (frozen word lists), ADR-034 (entity pages), ADR-035 (quality bars without hand checks), ADR-056 (the non-destructive map of `/jaringan`)

## Context

One organisation is stored as many rows. `PT Daya Energi Bersih Nusantara (Denera)` is spread over eight rows and 117 mentions. A draft ADR proposed fuzzy matching at ingestion, automatic aliases and a new unique key. Two independent read-only reviews on 2026-12-29 measured that draft against production and both rejected it.

**The store on 2026-12-29:** 472,943 entities (185,559 organisations, 152,869 persons, 134,515 locations) and 3,920,053 mentions. 59.1% of entities have one mention. About 2,700-4,800 rows are added a day.

**What already exists:** `UNIQUE (normalized_name, entity_type)`, an atomic upsert, one writer thread, 2,804 aliases, and `scripts/merge_entities.py` with an undo ledger (2,605 merges, 22 undone).

**What is broken:**

| Defect | Where | Effect |
|---|---|---|
| Aliases and the in-run cache have no entity type | `sql_alchemy_knowledge_data_source.py:261-266`, `knowledge_extractor.py:465,478,499,511` | 75 cross-type collisions: the places Mina and Toba and the person Tifa go to listed companies. 5,539 names exist under more than one type |
| Cache entries are kept after a rollback | `knowledge_extractor.py:383-395,478,511-519` | Later articles use an entity id that was never committed |
| The oldest organisation wins a shared key | `sql_alchemy_knowledge_data_source.py:285-289` | 178 keys point to a row with fewer mentions |
| Names made only of legal words share the empty key | `knowledge_extractor.py:259-260,503-504` | Such a name resolves to the row `PT Tbk` |
| Ticker lookup replaces the name lookup | `knowledge_extractor.py:504`, `ingest_ksei_ownership.py:89` | Dormant in extraction (944 of 944 tickers are held). The same shape left 34 duplicate rows in the KSEI ingest |
| Anchors are sorted again for every name | `entity_resolution.py:69` | 2.2-4.87 ms per organisation |
| A merge destroys affiliations and quote speakers | `merge_entities.py:171-212` | `person_org_affiliations` cascades away and `article_quotes` is set to NULL. A Phase 1 backfill would lose 1,885 and 979 of them, and undo restores neither |
| A past survivor can never be merged away | `entity_merges_survivor_id_fkey` | Blocks 2 planned merges today, and about 9,000 more entities after a backfill |
| Undo sees one batch | `merge_entities.py:459-517` | An undo is exact only for a survivor's newest merge. 67 survivors already hold open merges from two batches |
| A merged id is a dead page | `web/app.py:449-467` | `/entitas/{id}` returns 404 |

## Decision

1. **Ingestion links by exact key only.** No similarity score, co-occurrence, acronym length or model links an entity while an article is being stored.
2. **Variants are merged by strict, explainable rules in `merge_entities.py`,** after extraction, where every merge is logged and can be undone.
3. **The merge tool is repaired before any backfill.** Phase 1 may not start until Phase 0 is live.
4. **The existing unique key stays.** `entities` gets no new column and no second key.

### Ingestion (Phase 0)

- **Typed keys.** Every cache is keyed by `(entity_type, normalized_alias)`. `load_alias_map()` takes the type from `JOIN entities`, so there is no DDL. The KSEI ingest reads the same map and changes with it.
- **Staged per article.** New entries go to a stage that lookups read first. The stage is published after `session.commit()` and dropped after a failure.
- **Load order.** Organisations load by `mention_count DESC, entity_id ASC`, and the first row wins a key. An empty `normalise_org` key is neither stored nor looked up.
- **Ticker, then name.** The two lookups run in sequence:

```python
res  = resolve(name, None, anchors)
key  = normalise_org(name)
held = by_ticker(res.ticker) if res.ticker else None
if held: return held                                   # the ticker holder wins, as today
same = by_name(key) if key else None                   # always tried
if same and (res.ticker is None or same.ticker in (None, res.ticker)):
    if res.tier == 1 and same.ticker is None:          # the company itself, never a branch
        attach_ticker(same, res.ticker)
    return same
return upsert(name, ticker=res.ticker if res.tier == 1 else None)
```

- **`attach_ticker` never overwrites.** It writes only when the entity has no ticker and no other entity holds it. Each change logs one `entity_ticker_removals` row (`old_ticker = ''`, batch `ingest-YYYYMMDD`), so `--undo-batch` reverses it.
- **Branches never inherit the parent's ticker.** A tier 2 name links to the ticker's holder if there is one; otherwise it is stored without a ticker.
- **The KSEI ingest uses the same lookup order.** Its spaced-name fallback (`holder_ticker`) counts as tier 1.
- **Anchors are sorted or indexed once per run.** Results do not change.

### Merge and undo (Phase 0)

```sql
-- constraint name verified on newsaggregator and newsaggregator_test, 2026-12-29
ALTER TABLE entity_merges DROP CONSTRAINT IF EXISTS entity_merges_survivor_id_fkey;
CREATE INDEX IF NOT EXISTS entity_merges_merged_id
    ON entity_merges (((merged_entity->>'entity_id')::bigint)) WHERE undone_at IS NULL;
```

Dropping the key lets a past survivor be merged away while its old ledger rows stay unedited. Rewriting `survivor_id` instead would change the history that undo depends on. The code must also run before the migration is applied: until then such a merge fails and its group rolls back, as today.

1. **Affiliations** move on the person side and the organisation side. The primary key is `(person_entity_id, org_entity_id, is_former)`. When the survivor already has that key, its row stays unchanged and the merged entity's row is deleted. Moved and deleted rows are both stored whole in the ledger JSON, because the table has no surrogate id.
2. **Quotes** move on `speaker_entity_id` and `speaker_org_id`. The ledger stores the `quote_id`s per column.
3. **Undo restores both,** and `mention_count` is recounted for the survivor and the restored entity in every undo. A recount writes only when the count differs, as `undo_merges` does today, so an undo with no later mentions stays exact row for row.
4. **Undo crosses batches, newest first.** To undo a merge, the tool also takes back every later open merge that depends on it, then applies the ones that were not targeted again, in their order and under their own batch ids. A later merge depends on it when it shares the survivor, or when it merged away an entity at the other end of a stored affiliation or relation.
5. **Undo refuses** (exit 2, naming the blocking merge, nothing changed) when the survivor, or an entity whose ticker the batch changed, was itself merged away later and that merge is not being undone. One undo is one transaction.
6. **The oracle for tests:** after an undo, the tables equal the starting state with only the remaining merges replayed.

### Redirect (Phase 0)

When `/entitas/{id}` finds no entity, it follows open ledger rows (`undone_at IS NULL`) to the live survivor and returns HTTP 302, keeping `?lang=`. The walk is bounded and stops on a loop. With no live person or organisation at the end, the answer stays 404. It is a 302 and not a 301 because an undo brings the old page back.

## Rejected, with the measurements

| Proposal | Why not |
|---|---|
| Auto-merge at `WRatio >= 92` | Precision 61.6% for persons, 59.4% for organisations, 48.6% for locations: about 460 wrong links a night. The draft's own pair to keep apart, `PT Sumber Makmur` / `PT Sumber Makmur Jaya`, scores 95.0. `Komisi II` / `III DPR RI` scores 96.97 |
| Borderline 82-91 with a co-occurrence boost | 6.7-14.3% precision after the boost. Related but different bodies appear together most often |
| Automatic alias write-back | About 16,600 wrong aliases in 30 days (38%). Aliases feed `/entitas` search, headline choice and `/jaringan`, and an ingestion link leaves no record to undo |
| Global acronym aliases at `len >= 4` | 1,835 bracketed single words are ambiguous (`DKPP`, `APPI`, `METI`). `(Danera)` would capture the unrelated `PT Danera` |
| Stripping `Kota` / `Kabupaten` | Merges different governments: 125 pairs, 150,606 mentions |
| Blind title or bracket stripping for persons | 29-30% wrong. `Menteri Keuangan` becomes `keuangan`; `A (27)` and `A (53)` become one person |
| A unique key on the stripped name | 19,305 surplus rows collide (18,077 under the second review's key), and two real bodies with one key could no longer be stored |
| Dropping `CV` from the organisation key | 11 names exist as both a CV and a PT |
| Strict bracket rules at ingestion | Same rule, but with no ledger row to undo. Reopen only if duplicates that live until the nightly merge are shown to harm readers |

## Phases 1-3 (design only; no tickets yet)

**Phase 1: organisation backfill.** Take a `pg_dump`, run the existing ticker plan, then 100 strict groups, then the rest: about **9,221 merges and 48,200 mentions**. Two names merge when their keys are equal after these rules, and the key has at least two words:

- **R1:** drop `PT`, `Tbk` and `Persero`, also as a bracket. `CV`, `Yayasan` and `Koperasi` stay in the key, so a `CV` never merges with a `PT`.
- **R3:** drop a bracket that holds the initials of the words before it, trailing or mid-name: `Badan Siber dan Sandi Negara (BSSN)`.
- **R4:** drop a bracket built from prefixes of those words, trailing or mid-name: `Kejaksaan Tinggi (Kejati) Banten`.
- Any other bracket (place, unit, age, unproven acronym) stays in the key.

Two holds keep 717 of the 9,938 planned merges out: two-word names that differ only by legal form, and a contested acronym, where this long name carries under 5% of the acronym's mentions. Two different tickers or a KSEI collision always hold. The pooled rules had 1 wrong and 1 unclear in 1,000 (one-sided 95% lower bound 0.9937, measured before the holds). Afterwards rebuild `canon.npz` and the network windows together, rebuild `ksei_ownership_deltas`, and restart the web server.

**Phase 2: nightly step.** `--plan strict-key --since 7d` runs as a child process after extraction and before co-mentions and the graph builders. Every nightly table then sees final ids.

| Guard | Limit | Action |
|---|---|---|
| Switch `ENTITY_NIGHTLY_MERGE` | `off` (default), `dry`, `on` | Three `dry` nights before `on` |
| Merges in one night | > 500 | Merge nothing, alert |
| New spellings into one entity in one night | > 5 | Hold the group, alert |
| Group size | > 8 | Hold the group, list it |
| Undone nightly merges | > 1% of all so far | Switch to `off` |

A failed step appears in the nightly Telegram line and does not stop the later builders. Entry needs 7 stable nights after Phase 1. The step stays on only if the first 628 fresh merges hold at most 2 wrong or unclear, which gives a lower bound of 0.99.

**Phase 3: reviewed lists and hygiene, each optional.**

- **Audited lists, applied once:** 1,006 person merges (three or more words) and 397 R5 acronym pairs, including Denera. The lists are the authority, not the rules behind them.
- **Spelling:** `Kab.` and `Prov.` to their full forms, accents (NFKD), dashes, `&` to `dan`. `Kec.` and `Kel.` stay out: 3 of 77 were wrong, because village and district names repeat.
- **Prompt:** no appended acronyms, no unnamed office holders as persons. This changes the hash pinned in `tests/unit/test_sys319_acceptance.py:115`, so it needs its own ticket and a measured run.

## Caveats the owner accepts before Phase 1

1. **The precision figures come from an AI rater, not from human gold labels.** The rater knew which rule was being tested.
2. **Older graph snapshots of merged organisations are lost.** Dated rows in `entity_structural_gaps`, `entity_drift_bridges`, `entity_effective_ownership` and `entity_blast_ppr` cascade away, their builders write only the current date, and undo does not restore them. The `pg_dump` is the only way back.
3. **The gain is modest.** All phases together remove about 10,600 rows: 2.2% of the catalogue; the organisation merges are about 5% of organisations. Most remaining duplicates need context that no name rule has. Denera ends with 93 of its 117 mentions on one entity.

## Consequences

- A missed duplicate stays visible and can be merged later. That is the error this design prefers.
- Mentions that arrive under a retired spelling after a merge stay on the survivor when the merge is undone.
- Phase 0 costs $0 in model calls. Its one migration is additive apart from the dropped constraint, and the owner applies it to production with `migrate.py --prod` after a backup.
- **Rollback:** revert the commits. The foreign key can be restored only while no past survivor has been merged away.

# Entity pages: strategy (CTO, 2026-11-21)

PM: `../product-manager/entity-pages.md`. This follows entity-links' stop at G2 (`entity-links.md`).

## Verdict
Build C, but **canonicalisation comes first**. Pages, co-mentions, the watchlist and entity-scoped Q&A all inherit the alias table's precision. Building `/entitas` on today's fragmented persons and organisations would show KPK as 8 pages and split Prabowo. For listed companies, C would work today. For the politics/economy universe the owner wants, it would not.

## Technical calls
| Need | Choice | Why |
|---|---|---|
| Merge candidates | Deterministic rules over `entities`: normalised name, "Name (ACRONYM)" <-> "ACRONYM" <-> "Name", title/honorific strip (Bapak, Ibu, H., Dr., Ir.), the "RI"/"Republik Indonesia" suffix, edit distance <= 1 for long names | Exact rules over similarity wherever a wrong match would persist (entity-links principle 1). They are free and testable. |
| Merge apply | Reuse SYS-117's merge tool (dry-run report, `entity_merges`, exact undo) and widen it from listed companies to any type | Already built and QA'd. It needs a scope change, not a new tool. |
| Ambiguous queue | LLM adjudication only for pairs the rules can't settle, on a 200-pair pilot with a hard daily cap, under `api_usage_log` `kb:<model>` | Its precision is measured before use, the G2 lesson. If the pilot is under 0.95, the queue goes to the owner's review instead. |
| Mononyms | Per-mention resolution: a bare surname maps to the full name only when that article names exactly one matching full name; otherwise it stays unresolved | One name can mean two people. A global merge would be a one-way error. |
| Keep it clean | Resolve on write: the extractor's normaliser looks names up in the widened alias table (extends SYS-119 beyond listed companies) | Without it the nightly extraction re-creates variants, and the merge rots. |
| Co-mentions | A nightly precomputed table (pair, n_articles, n_outlets, NPMI, last_seen), built by SQL from `entity_mentions` with hubs excluded. Pages read it; nothing is computed per request. | 2M mentions; the web app must stay light (one uvicorn worker) |
| Page | FastAPI + Jinja + htmx, as in Tanya Berita. Postgres reads only; no FAISS load for the page itself. Strings in `core/web_copy.py`. | Same stack and rules (no `| safe`) |
| Wikidata | **Revised 2026-11-21 late (owner's reviewer): used as a merge key only.** A QID for top-500 persons and government bodies, auto-accepted only on one exact multi-word match of the right kind (P31 human or organisation). Responses are cached in a file so a run reproduces. Multi-word aliases feed `entity_aliases`; single-word ones never do. Facts beyond the identifier stay gated. | Registry-first beats LLM judgement for merges. Wikidata is free and needs no key. The cache keeps the pipeline offline after the one lookup. |
| Batch size | **Revised 2026-11-21 late:** batch 1 is the top 500 persons and organisations (≥ 242 mentions each, 0.328 of raw person+org mentions). Batch 2 (ranks 501–2000) runs only after batch 1's hand check. | Measured long tail (EXPERIMENTS.md 2026-11-21 concentration). A smaller batch gives an earlier hand check and a smaller blast radius. |

## Money and load
- LLM: $0 for pages, co-mentions, the watchlist and scoped Q&A. Canonicalisation costs a single-digit dollar amount one-off (estimate, confirmed by the pilot). Extraction keeps priority on the SumoPod balance.
- Host: one nightly SQL job (minutes) after extraction, outside the crawl windows. Nothing loads e5-large or FAISS (the DBT-74 lesson).

## Risks
| Risk | Answer |
|---|---|
| A wrong merge poisons every later page | Dry run; the owner reviews the top-mention merges; pg_dump; tested exact undo; a 100-merge hand check >= 0.95 before the apply |
| Over-merging two people (Prabowo / Listyo Sigit Prabowo) | Mononyms are never merged globally; a 50-article spot check for cross-merges is an AC |
| Co-mention rail is mostly noise | NPMI + >= 3 articles + >= 2 outlets + hub list; precision@10 check; fallback to "same story" links |
| Scope creep back into typed relations | Out of scope in every ticket; only KSEI typed facts are shown |

## Reversibility
- Pages and the rail: two-way doors.
- Merges: reversible through SYS-117's undo, but expensive to find once bad merges spread into the pages. That is why a hand check comes before any apply.

## Status
- Proposed 2026-11-21, together with PM.
- 2026-11-21 late: the owner aligned on C done properly. The bars are pre-registered in `../product-manager/entity-pages.md`, with the hub rule fixed as a LOCATION in ≥ 5% of articles.

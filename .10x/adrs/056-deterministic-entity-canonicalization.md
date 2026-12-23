# ADR-056: A deterministic, non-destructive alias map makes one person or company one node on /jaringan

**Status:** accepted (owner, Item 131, 2026-12-23) · **Ticket:** SYS-350 #724 · **Related:** ADR-055 (the network), ADR-034 (entity pages), `scripts/merge_entities.py` (the destructive merge, untouched)

## Context

One person or company is several entities: Garibaldi Thohir / Garibaldi (Boy) Thohir / Boy Thohir, Andi Syamsuddin Arsyad / Haji Isam, Danantara / Danantara Indonesia, PT X / X. On `/jaringan` that served `Garibaldi (Boy) Thohir -> PT Trinugraha Thohir -> Garibaldi Thohir` as a "hidden path" and let `danantara` fill 5 of 12 search rows with repeats. A read-only prototype (2026-12-23) found 5,094 groups folding 5,561 of 457k entities, 979 folded nodes in the 12m network and 8 edges there joining an entity to itself; no group held two tickers, two types or two KSEI rows of one issuer.

## Decision

1. **An alias map, never a DB merge.** `core/entity_canon.py` (pure rules, no I/O) builds `alias entity_id -> canonical entity_id`; `scripts/build_entity_canon.py` (own process, read-only session, JIT off, asserts `transaction_read_only = on`) writes `canon.npz` (`alias_id`, `canon_id`, sorted, fixed zip timestamp: equal maps give equal bytes) next to the window files. Nothing in `entities`, `entity_aliases` or `entity_merges` changes. Deleting `canon.npz` restores the ADR-055 behaviour.
2. **Canonical = the most mentioned member, ties the lowest id; every canonical id maps to itself.** Input is sorted and unions are tried in a fixed order, so shuffled input gives the same file.
3. **Rules, same type only, in this order:** (1) a reviewed seed list keyed by (type, normalised name): Garibaldi Thohir / Garibaldi (Boy) Thohir / Boy Thohir, Andi Syamsuddin Arsyad / Haji Isam, R Budi Hartono / Robert Budi Hartono, Danantara / Danantara Indonesia, Pegadaian, Djarum; (2) an `entity_aliases` row whose alias names another live entity of the owner's type; (3) organisations equal under `normalise_org`, or `Long Name (ACR)` with ACR the initials of the long name, shared name >= 2 words; (4) persons equal after honorifics or after dropping a parenthesised nickname, shared name >= 3 words, no digits, first word not a rank or office.
4. **Refused merges (checked on every union):** two tickers; two types; both sides holding KSEI rows (`entity_relations`, `source = 'ksei'`) of one issuer; `KSEI_PERSON_HOMONYMS`; two-word person names and one-word organisations outside the seed list. "Budi Hartono" stays alone (a motorcyclist, an artist and the Djarum owner), as do Danantara Asset Management, PB Djarum, DSI vs PT DSI and Muhammad Rizky vs Muhammad Rizky (Rizky Billar).
5. **Readers.** The network builder (`build_general_network.py`) maps every article's entity ids and the affiliation rows before counting, so an article naming two aliases counts once and no edge joins an entity to itself. For windows up to 12m it also counts the unmapped network from a second pair state that holds only articles with a folded id (`self_edges_before`, `nodes_folded`; `self_edges_after` is read off the written window). `/api/jaringan/entities` asks the search for 10 rows per slot, keeps one row per canonical entity named by it with the matching name in `matched`, and still returns up to 12 distinct entities; `/api/jaringan/path` and `/expand` map alias ids first, and two aliases of one entity are `no_clean_path` (HTTP 200, no hops). Without `canon.npz` every reader behaves as before and the response rows keep their old shape.
6. Fuzzy or edit-distance matching, LLM or embedding judging, Wikidata and more seed entries are out of scope; so are the path-proof rule and KSEI ownership links (SYS-351).

## Consequences

- A wrong seed or rule is fixed by editing the list and rebuilding one file; no data is lost and no merge needs an undo.
- The alias map is only as current as its last build: a new entity is its own node until `build_entity_canon.py` runs again. Scheduling it is a later ticket.
- The unmapped counts for 12m cost a second `PairState` of the pairs in alias-bearing articles; the gate is the ADR-055 builder peak (< 350 MB), re-read on the live run.

# ADR-057: /jaringan grows one graph around one entity and opens in 3D (Cosmograph), served by a committed build and a gzipped ego API

**Status:** accepted (owner, Item 131, 2026-12-23; the four decisions below confirmed in event e2315) · **Tickets:** SYS-354 #728 (the API, this ADR) → SYS-355 #729 (the 3D engine bundle) → SYS-356 #730 (the page) · **Amends:** ADR-054 and ADR-055 (zero-build rule, for `/jaringan` only) · **Related:** ADR-055 (the network), ADR-056 (alias map, strict proof, KSEI ownership), ADR-037 / SYS-348 (public-safe mode)

## Context

The 2D Canvas explorer (SYS-346) shows the 400 busiest hubs of a window (39 KB gzipped, but sent raw) and grows by `/expand`, which has no ownership. Only 562 of the 6,871 KSEI pairs have both ends in the 12m news network, so painting ownership on the news graph would lose 92% of it. The owner approved the Cosmograph v2 3D map: one graph grown from one entity, ownership and proven news in the same picture, a proof card on every link.

## Decision

1. **One ego graph, stateless.** `GET /api/jaringan/ego?a=<id>&n=150&x=<ids>&w=12m` returns the union of KSEI rows (`ksei.npz`) and strict-proven news edges (SYS-351: >= 2 naming articles from >= 2 outlets). An issuer that is in no window is a node typed `issuer` (its entity type is unknown to the news data; a holder that is in no window keeps its KSEI type). Order is one fixed total order, so `n=300` starts with the nodes of `n=150`: ring by ring from `a`; inside a ring ownership first (controller, affiliate, holder, then the larger stake), then news (more naming articles, then the higher NPMI), ties by entity id. `x` (the first 8 ids, alias-mapped) appends each listed node's 24 best neighbours in the same order. `n` is clamped to 1-2,000. Links are capped at 4 x nodes: every ownership link and each node's link to its parent stay, then the strongest news. A pair with both layers is one link carrying both field sets. The answer is columnar (`nodes`, `links` as arrays, `null` where a layer is absent) with a deterministic `x`,`y` per node (the window layout, or a fixed offset from the parent for an entity that is in no window), and clusters are computed on the returned graph (Louvain, seed 42).
2. **Who is grown through.** A mega-hub, a LOCATION or a holder of more than 15 issuers may be `a` but is never grown through; mega-hubs and LOCATIONs appear only as `a`. Custodians are never in `ksei.npz` and stay out. A window without the evidence arrays returns ownership links only. An unknown id is HTTP 200 with 0 nodes and a message. Without `a` the server picks a fixed default (the person or organisation with >= 1 KSEI row and the most strict news links, ties by id) and lists the top 3 as `examples`.
3. **`GET /api/jaringan/proof?a=&b=&w=`** is the proof card of one link, fetched on tap: its KSEI rows (`stake_pct`, `holder_kind`, `as_of`, no rupiah value) and up to 4 naming articles (one per outlet first) with outlet, ISO date, `lang="id"`, the naming snippet and the disclaimer "disebut bersama, bukan afiliasi atau pelanggaran" / "co-mentioned, not affiliation or wrongdoing". Dates come from a new read-only DB method `dated_headlines` (`sitemaps.posted_at`); `headlines()` keeps its 3-tuple because older readers and their test fakes return it.
   **Amended by SYS-359 (#738):** with public-safe on (the default) the server sends no article body text: `snippet` is empty on `/proof` and `/path`, source cards and `POST /api/query` alike, and the count line reads "both named in N articles from M outlets". Only the private view (`NUSARADAR_PUBLIC_SAFE=0`) shows the naming snippet.
4. **Public-safe mode on `/proof` and `/path`.** A proof article whose headline or snippet matches the ADR-037 benchmark-wrap patterns is shown as the SYS-348 link-card stub (outlet and link kept) with an empty snippet. Before this ticket `/path` only withheld the snippet.
5. **Gzip for the JSON and the static script only.** `/api/jaringan/*` and `/static/jaringan.js` are gzipped for a client that accepts it and carry `Vary: Accept-Encoding`; every other route is untouched.
6. **The zero-build rule is amended for `/jaringan` only (owner decisions, e2315):**
   1. `/jaringan` opens in **3D by default**, with a 2D toggle button and a `JARINGAN_3D=0` off-switch that serves the 2D page.
   2. The **built 3D JS bundle, its worker, the licence notices and a hash file are committed to git**. The server and `pytest` never need `npm`; `npm` is a developer-only step run when the bundle is rebuilt (SYS-355). ADR-054's kill-list (Node, bundler, D3, WebGL) still holds for every other surface.
   3. **Node caps:** start at 150, safe default 300, adaptive up to 1,000 on phones and 2,000 on desktop (the API ceiling is 2,000).
   4. **Release relies on adaptive quality** (150 / 300 nodes) without blocking on a Helio G99 phone gate.

## Consequences

- Cost: $0. No LLM, no embedding, no migration, no write; the readers are numpy over the loaded windows plus two read-only Postgres lookups (names, dated headlines), and the service imports no ML module.
- Gate (AC5, live): cold p95 < 200 ms for `ego` at n = 150 / 300 / 1000 / 2000 and for `/proof` on 20 random links, n=150 body <= 15 KB gzipped, 0 ML modules.
- The ego graph keeps the SYS-351 rule that co-naming is not a relationship claim: copy says "named together" and every news proof carries the disclaimer.
- `person_org_affiliations` roles as links, weak links drawn dashed and a custodian toggle stay out (SYS-355 / SYS-356 or later).

## Alternatives rejected

- **Grow the 2D `/expand` with ownership:** it has no ring order, no cap on links and no proof card, and each click is a new request.
- **Send the whole window to the 3D client:** a 12m window is far larger than any screen; the page would pay for a graph it never shows.
- **Keep the page zero-build with WebGL by hand:** a 3D force layout and picking is the engine the bundle exists to supply.

# Entity pages

`/entitas` lets a reader find a person or organisation and open its dossier. The dossier holds a Linimasa (a timeline of event moments, paged by keyset), recent headlines, weekly activity bars, the co-mention rail and, for listed companies, the KSEI block. The pages read Postgres only and never load the embedding model.

## Sub-features

- `entitas-rising`: `GET /entitas` with no `q` shows the rising directory, with cards `a.entity-dir-card` and names in `.entity-dir-name`.
- `entitas-search`: the live search. Typing in `#entity-q` sends `GET /entitas?q=..&jenis=..` with `HX-Request` and swaps `_entitas_results.html` into `#entity-results-box`. Rows are `a.entity-row-link` with `.entity-row-name`.
- `entitas-kind`: the `jenis` chips (`PERSON`, `ORGANIZATION`, empty for both) filter the same search.
- `entitas-page`: `GET /entitas/{id}` shows `#entity-name` and the sections `#linimasa-section`, `#berita-section`, `#aktivitas-section`, `#rail-section` and `#ksei-section`. The ones without data are left out.
- `entitas-linimasa-more`: `li.timeline-more button[hx-get]` asks `/entitas/{id}/linimasa?before_date=..&before_id=..` for the next `li.timeline-moment` items.
- `entitas-404`: an unknown id or a location returns HTTP 404 with the search page and its not-found notice.

## How to get to it (user POV)

- Choose the Entitas link in the masthead.
- Choose a rising entity on the home page.
- Choose a co-mention name in an entity page's rail, which goes to another `/entitas/{id}`.

## Driving it with verify_web.py

Preconditions:

- An instance is launched (cold is enough) and `doctor` passes.

- **Directory.** Run `venv\Scripts\python.exe .claude\skills\verify-web\scripts\verify_web.py drive entitas --query "Bank Indonesia"` (omit `--query` to take the first rising card). `entitas landing` finds `#entity-q` and `#entity-results-box`.
- **Live search.** `live search fragment` sends the htmx GET and checks the answer is a fragment (no `<html>`) with `a.entity-row-link` rows. `query found by name` picks the row whose name equals the query.
- **Dossier.** `entity page` opens that row's `href` and checks that `#entity-name` equals the name. `dossier sections` requires `#berita-section` and lists the others present.
- **Load more.** `Linimasa load-more` follows the button's `hx-get` and checks for new `li.timeline-moment` whose `data-event-id` was not on page 1. It is `skipped` when the entity has a single page.
- **404 (by hand).** `GET /entitas/999999999` returns HTTP 404.
- **Proof.** `NN-entitas-*.html`, `NN-linimasa-next.html` and `verdict.json`. `smoke` runs exactly this journey.

## Gotchas

- The first rising card changes daily, and a rising entity can have no Linimasa.
- **Load-more is unreachable on live data as of 2026-12-08.** The most any person or organisation has is 13 `shown` moments, and the page size is `TIMELINE_PAGE_SIZE = 20`, so `li.timeline-more` never renders and the step reports `skipped`. Count the moments with `SELECT entity_id, count(*) FROM entity_events ee JOIN events e USING (event_id) WHERE ee.shown AND e.status <> 'retired' AND e.event_date IS NOT NULL GROUP BY 1 ORDER BY 2 DESC LIMIT 1`. Until that count passes 20, a change to paging is not verified by this journey: say so, and rely on the SYS-262 tests.
- The search matches aliases, so the exact-name row may not come first. The harness picks by name and fails `query found by name` if the name is missing.
- A malformed `before_date` returns HTTP 400 with an empty body, and `before_id` without `before_date` does too. That is intended, not a crash.
- The cold p95 of `/entitas` pages has its own check (`scripts/check_timeline_p95.py`, SYS-283). This journey does not measure latency.

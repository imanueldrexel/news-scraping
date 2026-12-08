# Home page

The home page (`GET /`) greets the reader with the date line and a hero line built from the corpus size. It shows the question form with its topic, portal and date filters, and a strip of entities rising this week.

## Sub-features

- `home-hero` shows the dateline and the hero line from `SiteStatsCache` (article and portal counts, last update in WIB).
- `home-form` shows the question box `#query-input`. It posts to `/api/query/form` and puts the result into `#thread`.
- `home-filters` lists the topics `#filter-topic`, the portals `#filter-source` (from the store), the `rentang` radios and the custom dates `#filter-from`/`#filter-to`.
- `home-prefill` puts `?q=` into the question box. The entity page's "ask" button links here.
- `home-rising` shows the rising-entities strip under `#rising-heading`.

## How to get to it (user POV)

- Open the site root.
- Choose the masthead link from any /entitas page.
- Choose the ask button on an entity page, which opens `/?q=<question about the entity>`.

## Driving it with verify_web.py

Preconditions:

- An instance is launched (cold is enough) and `doctor` passes.

- **Open home.** Run `venv\Scripts\python.exe .claude\skills\verify-web\scripts\verify_web.py drive home`. The `home renders` step finds `form#search-form` with `hx-post="/api/query/form"`.
- **Hero.** The `hero line` step finds non-empty text in `#hero-heading`.
- **Filters.** The `portal filter populated` step finds more than one `#filter-source option`, the "all portals" option plus one per portal with stored articles.
- **Prefill (by hand).** Request `GET /?q=Bank%20Indonesia` and check that `#query-input` has `value="Bank Indonesia"`. The value is cut at `RAG_QUESTION_MAX_CHARS`.
- **Proof.** `verdict.json` lists the steps, and the body is `NN-home.html` in the run folder.

## Gotchas

- `SiteStatsCache` caches the counts, so a crawl that lands during the run does not change the hero line straight away.
- The rising strip can be empty on a quiet week. It is not asserted.
- Google Fonts links in `<head>` are external. They do not load over plain HTTP checks, and nothing should depend on them.

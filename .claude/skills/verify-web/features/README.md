# Web UI verification map

This directory is the maintained source for verifying what a reader of the NewsAggregator web UI can do. Read this index before driving the app, then use the matching feature file as the recipe.

## Baseline preconditions

- The Postgres container is up on `localhost:5431`, and the `newsaggregator` DB has articles.
- A private instance is launched with `venv\Scripts\python.exe .claude\skills\verify-web\scripts\verify_web.py launch`, plus `--warm` for the search feature.
- `verify_web.py doctor` passes.
- The instance is never `127.0.0.1:8000`. That is the owner's server.

## Driving conventions

- The harness is HTTP. It sends the request htmx would send, with header `HX-Request: true` on fragment routes and the template's form field names, and it parses the returned HTML with BeautifulSoup.
- Select by template ids and classes from `newscrawler/web/templates/`, never by visible wording (the copy is in `core/web_copy.py`) or by position.
- Data is live and changes every crawl. Assert shape and links, not specific headlines or counts.
- No journey writes to the DB or calls an LLM. The `no LLM spend` step proves it on every run.

## Proof and skip reporting

- Proof is the run folder `reports\verify-web\<timestamp>\`: `transcript.jsonl`, the response bodies and `verdict.json`.
- A conditional step that has nothing to act on is reported `ok` with detail `skipped: <reason>`. An example is Linimasa load-more when the entity has one page. Never report it as verified.
- Report an unreachable path with the command and the unmet precondition, and never substitute another entry point.

## Feature entry contract

Each feature file has an H1 title and one paragraph, then exactly these H2s in order: `Sub-features`, `How to get to it (user POV)`, `Driving it with verify_web.py`, `Gotchas`. `tests/unit/test_ops68_acceptance.py` enforces this for every file listed below.

## Features

- [Home page](./home.md) covers the landing page: hero line, question form, filters and the rising-entities strip.
- [Tanya Berita question](./ask.md) covers asking a question: the retrieve step and its source cards, the follow-up form and the answer placeholder.
- [Entity pages](./entitas.md) covers /entitas: the rising directory, live name search, the entity dossier and Linimasa paging.
- [Health endpoint](./health.md) covers /api/health and /api/stats, which monitors and the doctor read.

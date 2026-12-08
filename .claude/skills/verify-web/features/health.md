# Health endpoint

`/api/health` is what monitors, the Tailscale check and this skill's doctor read. It returns HTTP 200 with `status: ok` only when every stats query succeeded, and otherwise 503 with `degraded` and the failed metric named. It also shows the vector counts on disk (`faiss_docs`) next to the counts this process searches (`faiss_in_memory`). `/api/stats` returns the raw stats.

## Sub-features

- `health-ok`: HTTP 200 and `status: ok`, with `articles_indexed`, `chunks_indexed`, `last_crawl` and `digests_generated`.
- `health-degraded`: HTTP 503 and `status: degraded`, with `errors` naming each metric that failed (OPS-06).
- `health-faiss`: `faiss_docs` holds the NEWS_L1/L2 `ntotal` read from the index headers. `faiss_in_memory` is `null` until the first question loads the indexes, then shows `loaded_at` and `docs` per level (DBT-16).
- `stats`: `GET /api/stats` returns the stats dict, or `{"error": ...}`.

## How to get to it (user POV)

- An operator opens `/api/health` in a browser or over the tailnet (OPERATIONS.md, "Auto-start & Remote Access").
- A monitor polls it, keyed on the HTTP code.

## Driving it with verify_web.py

Preconditions:

- An instance is launched.

- **Healthy.** Run `venv\Scripts\python.exe .claude\skills\verify-web\scripts\verify_web.py doctor`. `/api/health ok` shows HTTP 200, `status=ok` and the article count, and `corpus not empty` requires `articles_indexed > 0`.
- **Snapshot in use.** After `drive search` on a `--warm` instance, request `/api/health`. `faiss_in_memory.NEWS_L2.docs` equals `faiss_docs.NEWS_L2` unless a crawl saved since the last query.
- **Proof.** `NN-health.json` in the run folder.

## Gotchas

- Do not make the database fail on purpose to see `degraded` on the shared Postgres: the crawl and the owner's server use it. The degraded branch is covered by unit tests (`tests/unit` OPS-06).
- `faiss_docs` reads the files on disk, so it can move during a crawl while `faiss_in_memory` stays put until the next query. That is the designed lag, not a failure.
- After the ADR-040 cutover the FAISS fields are replaced by the Qdrant `health()`. Update this file in that change.

# Health endpoint

`/api/health` is what monitors, the Tailscale check and this skill's doctor read. It returns HTTP 200 with `status: ok` only when every stats query succeeded, and otherwise 503 with `degraded` and the failed metric named. It also shows the state of the vector store this process searches (`dense`, `dense_points`) next to the FAISS counts on disk (`faiss_docs`). A dense outage does not change `status` or the HTTP code: the search page still answers from the keyword search. `/api/stats` returns the raw stats.

## Sub-features

- `health-ok`: HTTP 200 and `status: ok`, with `articles_indexed`, `chunks_indexed`, `last_crawl` and `digests_generated`.
- `health-degraded`: HTTP 503 and `status: degraded`, with `errors` naming each metric that failed (OPS-06).
- `health-dense`: `dense` is Qdrant's `health()`: `ok`, `unavailable` or `encoder_mismatch`. `dense_points` holds the point counts of NEWS_L1/L2 in Qdrant (`null` for one that cannot be counted). `faiss_docs` still holds the `ntotal` of the FAISS index headers, which the crawl writes until P2-c (SYS-304). With `RAG_DENSE_BACKEND=faiss` the payload has no `dense` fields; it has `faiss_in_memory` (`null` until the first question loads the indexes, then `loaded_at` and `docs` per level).
- `stats`: `GET /api/stats` returns the stats dict, or `{"error": ...}`.

## How to get to it (user POV)

- An operator opens `/api/health` in a browser or over the tailnet (OPERATIONS.md, "Auto-start & Remote Access").
- A monitor polls it, keyed on the HTTP code.

## Driving it with verify_web.py

Preconditions:

- An instance is launched.

- **Healthy.** Run `venv\Scripts\python.exe .claude\skills\verify-web\scripts\verify_web.py doctor`. `/api/health ok` shows HTTP 200, `status=ok` and the article count, and `corpus not empty` requires `articles_indexed > 0`.
- **Dense store in use.** After `launch`, request `/api/health`: `dense` is `ok` and `dense_points.NEWS_L2` is close to `faiss_docs.NEWS_L2` (they differ by the chunks still queued for Qdrant). After `drive search` on a `--warm` instance, the server log's `rag retrieve` line ends with `dense=ok dense_ms=… dense_calls=…`.
- **Proof.** `NN-health.json` in the run folder.

## Gotchas

- Do not make the database fail on purpose to see `degraded` on the shared Postgres: the crawl and the owner's server use it. The degraded branch is covered by unit tests (`tests/unit` OPS-06).
- `dense=unavailable` in the log with `dense_reason=health_unavailable`, `encoder_mismatch` or `search_failed` means the answer's sources came from the keyword search alone.
- Do not stop the shared Qdrant container to see `unavailable`: the crawl writes to it. The outage branches are covered by unit tests (SYS-303).
- `faiss_docs` reads the files on disk, so it moves during a crawl; `dense_points` moves when the crawl's reconciler has written Qdrant.

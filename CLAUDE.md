# CLAUDE.md

NewsAggregator crawls ~30 Indonesian news portals and keeps the news-worthy articles. `newscrawler/core/importance_probe.py` is the filter: hard news in; recipes, gossip, sports and listicles out. It chunks and embeds those articles, stores everything in PostgreSQL, and builds three products: an entity knowledge base, a daily newsletter and a RAG search UI (`newscrawler/web/`). `PRD.md` is the product spec; `OPERATIONS.md` is the runbook (env vars, SQL health queries, schedule, backups).

This file holds only what no check can catch. Everything else is enforced: `tests/unit` (with the repo lints in `tests/unit/test_ops71_acceptance.py`), `tests/integration`, `.githooks/commit-msg` and the Stop hook in `.claude/settings.json`. A failing check's message names its rule, so read it rather than look for the rule here.

## Domain

- Only `newscrawler/` is live. `services/`, `shared/`, the root `docker-compose.yml` and `.env.example` are an abandoned prototype, and `model_inference/` is not wired in: don't extend them. The live Postgres is `docker/docker-compose.yaml`.
- Windows, Python 3.9: `venv\Scripts\python.exe -m pytest tests/unit -q` needs no DB and no network. `tests/integration` needs Postgres on port 5431 with a `newsaggregator_test` DB. `newsaggregator` is production: no test, probe or experiment writes to it.
- Settings come from env vars, read at import. `.env` (gitignored) is the live config. `requirements.txt` is the venv's `pip freeze`: regenerate it after any install.
- `lambda_handler.process_event` swallows every exception and logs it at INFO. A task that "did nothing" failed, so read `crawl_log.status` and `error_msg`.
- The schema is `scripts/migrate_*.sql`, applied in the order `MIGRATIONS` in `scripts/migrate.py` gives. `tests/integration` applies pending ones to the test DB. Production needs a backup and the owner's go first, and a ticket that adds a migration quotes a `tests/integration` run (DBT-22).
- An article the filter rejects is never saved (`rejected_filter` is terminal). This is by design, not a bug.
- Scrapers (`newscrawler/infrastructure/datasource/scrapers/`):
  - A crawler lists every hard-news section of its outlet; the base `Crawler` drops soft verticals and opinion columns by name.
  - Judge a branch from a 3-title sample (`scripts/experiments/sample_branch_titles.py`), never from its name: WARTAEKONOMI `otomotif` is business news.
  - Never narrow a source to its finance section. A source with no hard news is retired.
  - Run `scripts/check_crawlers.py --website NAME` before and after any scraper change, and put its health line in the issue.
- Reader-facing text is Indonesian and lives in `newscrawler/core/newsletter_copy.py` or `newscrawler/core/web_copy.py`.
- The web app runs one uvicorn worker, because sessions and pending turns live in memory.

## Workflow

- **Issue first.** Every bug or requirement gets a GitHub issue before any code, however small, with `/write-ticket`. `scripts/ticket.py lint-body` checks its form and `scripts/ticket.py next-id <AREA>` gives its ID. A bug found along the way gets its own ticket: report its ID and keep going unless it blocks.
- **Roles.**
  - Dev works one ticket with `/implement-issue`.
  - QA verifies it in a fresh session with `/qa-issue`, under `.claude/qa-rules.md`. Only QA closes tickets.
- **Criteria never need an owner hand check.** `owner` is for decisions. A factual bar is a `live:` script. A semantic bar is a `live:` run of the judge panel, measured on dev draws in an experiment before the build ticket (ADR-035).
- **Experiments.** Log every probe, benchmark or comparison in `EXPERIMENTS.md` the same session, failures included. Read its "Traps & settled questions" before any scraper or pipeline investigation.

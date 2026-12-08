# CLAUDE.md

NewsAggregator: crawls Indonesian news portals, keeps the news-worthy articles, embeds and stores them
(PostgreSQL + FAISS), and serves a daily newsletter and a RAG search UI. The live code is `newscrawler/`.

- Python: `venv\Scripts\python.exe`. Unit tests: `venv\Scripts\python.exe -m pytest tests/unit -q` (no DB, no network).
- Never write to the `newsaggregator` database (production).

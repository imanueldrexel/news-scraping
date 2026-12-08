---
paths:
  - "newscrawler/infrastructure/datasource/scrapers/**"
  - "newscrawler/core/importance_filter.py"
---

# Scraper judgement (OPS-74: no check can make these calls)

- A crawler lists every hard-news section of its outlet.
- Judge a branch from a 3-title sample (`scripts/experiments/sample_branch_titles.py`), never from its name: WARTAEKONOMI `otomotif` is business news.
- Never narrow a source to its finance section. A source with no hard news is retired.
- Run `scripts/check_crawlers.py --website NAME` before and after any scraper change, and put its health line in the issue.

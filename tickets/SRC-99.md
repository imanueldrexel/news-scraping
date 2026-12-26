# SRC-99 (#735) -- BLOOMBERGTECHNOZ: a dead longform URL serves the home page, and its menu text is stored as the article
Status: in-qa
Round: 0 / 3
Red commit: 01a02ab
Contract frozen: 2026-12-26

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a longform URL answered with the site's home page (HTTP 200, canonical `https://www.bloombergtechnoz.com`), when the crawler extracts it, then no result carries body text. | | no |
| AC2 | unit | Given a longform page whose canonical is the article, when the crawler extracts it, then it is returned with `extractor` = `site`. | | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src99_acceptance.py -q`

## Out of scope
- Other outlets' soft 404s; removing the dead URL from the sitemap; re-extracting stored rows.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-26: built (50c72d2). Live: the dead longform address now fails as `soft-404: served the home page`; 4 longform and 5 news pages still extract with `extractor=site` text.

# SRC-99 (#735) -- BLOOMBERGTECHNOZ: a dead longform URL serves the home page, and its menu text is stored as the article
Status: qa-passed
Round: 1 / 3
Red commit: 01a02ab
Contract frozen: 2026-12-26

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a longform URL answered with the site's home page (HTTP 200, canonical `https://www.bloombergtechnoz.com`), when the crawler extracts it, then no result carries body text. | unit; no-home-check mutant red; live dead longform address -> soft-404 | yes |
| AC2 | unit | Given a longform page whose canonical is the article, when the crawler extracts it, then it is returned with `extractor` = `site`. | unit; 4 live longform pages extract | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src99_acceptance.py -q`

## Out of scope
- Other outlets' soft 404s; removing the dead URL from the sitemap; re-extracting stored rows.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | AC1-AC2 | missing/relative/mobile canonical, the home address itself and the per-URL strike were unpinned; added tests/qa/qa_20261226 | covered |

## Dev log (newest first, 1-3 lines per session)
- 2026-12-26 QA r1 PASS (531b701). The reason is a per-URL strike and not a throttle answer, so the source is not switched off.
- 2026-12-26: built (50c72d2). Live: the dead longform address now fails as `soft-404: served the home page`; 4 longform and 5 news pages still extract with `extractor=site` text.

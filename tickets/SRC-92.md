# SRC-92 (#660) -- BLOOMBERGTECHNOZ: old-layout longform bodies start with the headline and the dateline prefix
Status: qa-passed
Round: 1 / 3
Red commit: 5755616
Contract frozen: 2026-12-25

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a saved copy of an old-layout longform page, when the crawler extracts it, then the first body paragraph starts with the lede, with no headline and no "Bloomberg Technoz, Jakarta -" prefix. | tests/unit/test_src92_acceptance.py::test_ac1_* | QA r1: yes |
| AC2 | unit | Given the same page, when the crawler extracts it, then `meta_data["extractor"]` is `site`. | tests/unit/test_src92_acceptance.py::test_ac2_* | QA r1: yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src92_acceptance.py -q`

## Out of scope
- The `?page=N` pages of this layout (the `[QA] #652` blocker); re-extracting stored rows; other layouts.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | -- | Red commit 5755616 is green at base 938593f (fixed earlier by #658, 2f4b7e7); red reproduced by QA at 9378d72 (2 failed: headline + dateline first, extractor=trafilatura). No crawler change to merge. | noted |

## Dev log (newest first, 1-3 lines per session)
- 2026-12-25 QA r1 PASS at 56b3a84: AC1, AC2 pass; green at base, red at 9378d72; all 5 live old-layout longforms are site-extracted and start at the lede; mutant (no article.details selector) fails 3 tests. Shared: tests/unit 7108 passed, 8 skipped, 4 failed (the known test_ops70 four); Technoz tests + qa_20261215 209 passed, 3 failed (test_qa_src88_followups headline cases, another source); acceptance tests unchanged since each red commit; merges cleanly with origin/dev 58c39d3 and fix-ops-94-kontan ac391dd.
- 2026-12-25 dev: no crawler change. #658 (2f4b7e7, the `article.details` selector) already fixed this: red 5755616 passes at 938593f, and both tests fail with the pre-fix crawler (git archive 9378d72: headline + dateline first, extractor=trafilatura). The 5 old-layout longforms live 2026-12-25 extract with extractor=site and start at the lede.

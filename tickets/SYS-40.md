# SYS-40 (#126) -- General-news newsletter sectioned by articles.topic, finance first, per-section cap; retire keyword assign_category; rewrite PRD/CLAUDE/OPERATIONS for the news-worthy scope
Status: qa-passed
Round: 1 / 3
Red commit: none -- legacy ticket, tests landed with the code (tests/unit/test_newsletter_sections.py)
Contract frozen: 2026-11-15

## Acceptance criteria (derived from the issue's Done-when; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | ? | a real `task=newsletter` over a general-news day (after SRC-34's first `task=all`) renders sections in the fixed order with finance first, no section exceeds the cap, `assign_category` is gone, unit tests cover the sectioning/order/cap offline with stub topics, the `newsletter_digests` row carries per-topic counts, PRD/CLAUDE/OPERATIONS updated, and the digest is read by the owner once and accepted on the ticket (owner read waived, owner 2026-11-14, QA verifies on a current edition).; Related: SYS-36 (#120), SYS-37 (#121) `articles.topic`; SRC-34 (#124); SYS-39 (#125); SYS-41 (#127); DBT-05 (#24) DBSCAN tuning; `migrate_phase3.sql` (`newsletter_digests`); PRD §7.7. | tests/unit/test_newsletter_sections.py (8); digests/2026-11-13.md; newsletter_digests 2026-11-13 | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_newsletter_sections.py -q` (QA-chosen; the ticket had none)

## Out of scope
the filter and topic model (SYS-36/37); extraction capacity (SYS-39 #125); vector-store capacity (SYS-41 #127); a per-topic email/Telegram delivery (not requested); changing DBSCAN parameters (DBT-05 / existing tuning stands, re-tune only if per-topic clustering measurably needs it -- log it in `EXPERIMENTS.md` if touched).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | - | PRD.md:411 (7.7) still says DBSCAN within each topic; SYS-40's own average-linkage replacement is documented in CLAUDE.md only | noted |
| N2 | 1 | NIT | - | CLAUDE.md line 7 still opens 'keeps only finance/economy articles' before the scope-change clause | noted |

## Dev log (newest first, 1-3 lines per session)

## QA log
- R1 QA 2026-11-15 (HEAD eb33532): test_newsletter_sections 8 passed; tests/unit 4416 passed / 5 skipped (no DB code changed, integration not run). digests/2026-11-13.md: 12 sections in order Pasar, Makro, Korporasi, Komoditas, Konsumen, Politik, Hukum, Bencana, Internasional, Teknologi, Kesehatan, Lainnya; every section shows <= 8 clusters (8,8,...,6) with a 'dan N berita lainnya' footer; newsletter_digests 2026-11-13 categories carries per-topic {shown, articles, clusters}. assign_category / NEWSLETTER_CATEGORY_KEYWORDS gone (test asserts). OPERATIONS.md env row present. Mutants (copy): cap 8->99 red (2), rank reverse red (1), finance-last order red (2). PASS.

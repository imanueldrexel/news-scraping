# OPS-85 (#671) -- Restyle Telegram phone PDF & teaser to Coastal Sky and fix USD/IDR BI-Rate % guard
Status: in-dev
Round: 0 / 3
Red commit: (none yet)
Contract frozen: 2026-12-17

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a v2 `EditionDoc` with `hook`, `market_strip`, `stat_of_day`, `sixty_seconds`, `lead_stories`, `quick_hits`, and `footer`, when `render_edition_doc_pdf(doc, output_path)` renders the phone PDF, then it uses all six Coastal Sky & Sunlit Butter tokens (`#E5F2FB`, `#FCFDFE`, `#162A3D`, `#D97736`, `#FFF9EA`, `#E8F7F2`), renders all sections and clickable source URLs with `0` literal `**`, and legacy `inline("**[IHSG](https://x.co):** 5.000")` emits `0` literal `**`. | | no |
| AC2 | unit | Given a 4-lead + 25-quick-hit `EditionDoc` (matching 2026-12-16 volume), when `render_edition_doc_pdf()` renders the phone PDF, then extracted text contains `0` literal `**`, multi-paragraph stories split without wrapping full stories in one `KeepTogether`, and the last page contains story/`Sekilas` body content alongside the footer (never a footer-only orphan page). | | no |
| AC3 | unit | Given an edition run with `YYYY-MM-DD-edition.json` and `NEWSLETTER_SEND_PDF=1`, when `scripts/run_scheduled_newsletter._deliver()` runs, then it renders the phone PDF via `render_edition_doc_pdf` (falling back to `render_edition_pdf` when `EditionDoc` is absent), and `render_telegram_teaser(doc, web_url)` produces escaped Telegram HTML `<= 4,096` chars with header, `hook`, `Papan Pasar`, 3-4 lead bullets, and `web_url`. | | no |
| AC4 | unit | Given `"BI naikkan suku bunga acuan jadi 6,25 persen, rupiah menguat ke Rp18.404"` (and similar BI-Rate/suku bunga/inflasi headlines), when `market_strip.build_market_strip()` extracts `USD/IDR`, then `value` contains `Rp18.404` and `change`/`change_pct` are empty/`None` (never `6,25`), while `"Rupiah menguat 0,45% ke Rp18.404"` still extracts `0,45%`. | | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops85_acceptance.py -q`

## Out of scope
- `/edisi` web routes/CSS (`SYS-312`), HTML email layout (`newsletter_html.py`), and LLM prompts (`SYS-311`).
- Enabling email delivery, editing `.env`, sending live Telegram messages, or writing to Postgres.
- Modifying frozen acceptance tests from earlier tickets.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)

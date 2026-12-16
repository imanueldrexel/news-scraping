# OPS-84 (#668) -- Responsive HTML email, Telegram/WhatsApp teaser card & phone-PDF whitespace fix
Status: in-dev
Round: 0 / 3
Red commit: (none yet)
Contract frozen: 2026-12-16

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a valid `EditionDoc` and `web_url`, when `render_email_html()` runs, then it outputs self-contained inline-CSS HTML using the Coastal Sky & Sunlit Butter tokens (`#E5F2FB`, `#FCFDFE`, `#162A3D`, `#D97736`, `#FFF9EA`, `#E8F7F2`), containing `Papan Pasar`, every lead story's multi-source links, `Sekilas`, and web edition CTA, with all dynamic text HTML-escaped and 0 external CSS dependencies. | | no |
| AC2 | unit | Given a valid `EditionDoc`, when `render_telegram_teaser()` and `render_whatsapp_teaser()` run, then both include the 1-line `hook`, compact `Papan Pasar` summary, 3–4 lead bullets, and `web_url`, stay `<= 4,096` chars, and escape HTML/Markdown properly. | | no |
| AC3 | unit | Given `NEWSLETTER_SEND_PDF=0` and `NEWSLETTER_EMAIL_ENABLED=1` (mocked transport), when `run_scheduled_newsletter._deliver()` runs, then it sends the Telegram teaser card + HTML email and writes `YYYY-MM-DD-whatsapp.txt` without rendering or uploading a PDF; given `NEWSLETTER_SEND_PDF=1` on a 4-arc fixture edition, `newsletter_pdf.build_edition_story()` splits 3–4-flowable stories cleanly instead of wrapping all flowables in one `KeepTogether`. | | no |
| AC4 | unit | Given email or Telegram transport failure, when `_deliver()` runs, then failures are logged and reported to the operator without raising or changing the scheduled job's exit code (`0` when the digest was written). | | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops84_acceptance.py tests/unit/test_newsletter_pdf.py tests/unit/test_scheduled_newsletter.py -q`

## Out of scope
- Automated WhatsApp Business API provisioning or billing (writes ready-to-send `YYYY-MM-DD-whatsapp.txt`).
- Subscriber management, signup UI, or double opt-in.
- Removing the full archive digest (`digests/YYYY-MM-DD.md`).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)

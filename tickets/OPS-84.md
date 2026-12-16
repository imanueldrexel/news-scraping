# OPS-84 (#668) -- Responsive HTML email, Telegram/WhatsApp teaser card & phone-PDF whitespace fix
Status: qa-passed
Round: 1 / 3
Red commit: 0769c6b81904d66f15dcd842b1fe0e4213c75905
Contract frozen: 2026-12-16

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a valid `EditionDoc` and `web_url`, when `render_email_html()` runs, then it outputs self-contained inline-CSS HTML using the Coastal Sky & Sunlit Butter tokens (`#E5F2FB`, `#FCFDFE`, `#162A3D`, `#D97736`, `#FFF9EA`, `#E8F7F2`), containing `Papan Pasar`, every lead story's multi-source links, `Sekilas`, and web edition CTA, with all dynamic text HTML-escaped and 0 external CSS dependencies. | `test_ops84_acceptance.py::test_ac1_*` | yes |
| AC2 | unit | Given a valid `EditionDoc`, when `render_telegram_teaser()` and `render_whatsapp_teaser()` run, then both include the 1-line `hook`, compact `Papan Pasar` summary, 3–4 lead bullets, and `web_url`, stay `<= 4,096` chars, and escape HTML/Markdown properly. | `test_ops84_acceptance.py::test_ac2_*` | yes |
| AC3 | unit | Given `NEWSLETTER_SEND_PDF=0` and `NEWSLETTER_EMAIL_ENABLED=1` (mocked transport), when `run_scheduled_newsletter._deliver()` runs, then it sends the Telegram teaser card + HTML email and writes `YYYY-MM-DD-whatsapp.txt` without rendering or uploading a PDF; given `NEWSLETTER_SEND_PDF=1` on a 4-arc fixture edition, `newsletter_pdf.build_edition_story()` splits 3–4-flowable stories cleanly instead of wrapping all flowables in one `KeepTogether`. | `test_ops84_acceptance.py::test_ac3_*` | yes |
| AC4 | unit | Given email or Telegram transport failure, when `_deliver()` runs, then failures are logged and reported to the operator without raising or changing the scheduled job's exit code (`0` when the digest was written). | `test_ops84_acceptance.py::test_ac4_*` | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops84_acceptance.py tests/unit/test_newsletter_pdf.py tests/unit/test_scheduled_newsletter.py -q`

## Out of scope
- Automated WhatsApp Business API provisioning or billing (writes ready-to-send `YYYY-MM-DD-whatsapp.txt`).
- Subscriber management, signup UI, or double opt-in.
- Removing the full archive digest (`digests/YYYY-MM-DD.md`).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| NIT-1 | 1 | NIT | AC2 | `_sample_edition_doc(giant=True)` in `test_ops84_acceptance.py` pads `sixty_seconds[0]` (~2,000 chars) and `inti` (not `judul`), so un-capped teaser is ~2,450 chars; 4,096-char cap is verified and mutation-killed by `tests/unit/test_newsletter_teaser.py::test_extreme_inputs_never_exceed_4096_chars`. | noted |

## QA log (newest first, 1-3 lines per round)
- 2026-12-16 QA Round 1 (Candidate `ba4117a`, Dev ledger `2d9882c`): tamper check clean (`git diff 0769c6b..HEAD -- tests/unit/test_ops84_acceptance.py` empty); `ticket.py verify OPS-84` -> `71 passed` (`rc=0`); `repo_rules.py check_all` (`rc=0`); targeted 9-file pytest suite -> `104 passed` (`rc=0`); temp-copy mutation testing `8/8 KILLED` (incl. retargeted `ops42_story_never_breaks` & `ops44_digest_not_promised`). 0 BLOCKER, 0 FOLLOW-UP, 1 NIT. `VERDICT: PASS`.

## Dev log (newest first, 1-3 lines per session)
- 2026-12-16 dev (branch `imanueldrexel/ops-84-email-teaser-pdf`, Red `0769c6b`, Candidate `ba4117a`): added `newsletter_html.py` (`render_email_html` with Coastal Sky & Sunlit Butter inline CSS), `newsletter_teaser.py` (`render_telegram_teaser`, `render_whatsapp_teaser`), and `scripts/notify_email.py` (SMTP/Resend adapter); wired `_deliver()` in `scripts/run_scheduled_newsletter.py` for Telegram teaser, optional HTML email, `YYYY-MM-DD-whatsapp.txt`, `NEWSLETTER_SEND_PDF` gate, and non-raising failure reporting; updated `_flow_phone_story` in `newsletter_pdf.py` to split 3-4-flowable arc stories; retargeted `ops42_story_never_breaks` and `ops44_digest_not_promised` in `qa_mutation_runner.py`.
- 2026-12-16 verification at `ba4117a`: `git diff 0769c6b81904d66f15dcd842b1fe0e4213c75905..HEAD -- tests/unit/test_ops84_acceptance.py` empty (`rc=0`); `ticket.py verify OPS-84` -> `71 passed in 16.26s` (`rc=0`); `repo_rules.py check_all` (`rc=0`); targeted pytest suite (9 test files incl. `test_sys310_acceptance.py`, `test_sys135_acceptance.py`, `test_repo_hygiene.py`, `test_newsletter_html.py`, `test_newsletter_teaser.py`, `test_notify_email.py`) -> `104 passed in 18.12s` (`rc=0`); `qa_mutation_runner.py` -> `ops42_story_never_breaks: KILLED rc=1`, `ops44_digest_not_promised: KILLED rc=1`.

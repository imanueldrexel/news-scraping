# OPS-42 (#242) -- Phone-first PDF for the 5-minute edition: narrow page, 11.5pt body, section bands, portal badge, linked titles with one tap-sized 'Baca di' link, AA contrast
Status: qa-passed
Round: 1 / 3
Red commit: none -- legacy ticket, tests landed with the code (tests/unit/test_newsletter_pdf.py::TestPhoneEdition)
Contract frozen: 2026-11-15

## Acceptance criteria (derived from the issue's Done-when; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | ? | The 2026-10-04 edition (replayed under SYS-83) renders to a PDF of ≤ 6 pages. The owner reads it on the phone in Telegram without zooming and confirms on this ticket. | AC1 changed (owner, 2026-10-05, issue comment): '<= 6 pages' became 'readable on the phone without zooming; no bare heading or link line at a page edge' on a 105x228 mm page with story splits; owner phone read waived 2026-11-14. digests/2026-11-13-ringkas.pdf: 7 pages, 105x228 mm, 4 titles in text, 3 links on each story page, no page starts on a link/band | yes |
| AC2 | ? | Unit tests: page size and body font size as configured; every Berita Utama title appears in the PDF text and is a link annotation; one "Baca di" link per story; every story is one `KeepTogether`; every text colour in the stylesheet ≥ 4.5:1 against white (computed in the test). | TestPhoneEdition in test_newsletter_pdf.py (32 passed); 4 copy mutants red (font 9, low-contrast #bbb, A4 page, KeepTogether removed). Story-level KeepTogether became 'title+first sentence kept together' by the owner's 2026-10-05 split decision | yes |
| AC3 | ? | The A4 full-digest PDF still builds (OPS-40's tests pass).; ---; Tracker: #244 | test_newsletter_pdf.py A4 tests pass (OPS-40/41) | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_newsletter_pdf.py -q` (QA-chosen)

## Out of scope
- (none listed)

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | - | pypdf text layer of the phone PDF shows U+007F for the bullet and U+FFFD around the dot in the date line; text-layer artefact of the subset font, glyphs not visually inspected (no renderer in the venv) | noted, UNVERIFIED visually |

## Dev log (newest first, 1-3 lines per session)

## QA log
- R1 QA 2026-11-15 (HEAD eb33532): test_newsletter_pdf 32 passed; tests/unit 4416 passed / 5 skipped. See AC rows. PASS.

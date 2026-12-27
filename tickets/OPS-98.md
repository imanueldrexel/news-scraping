# OPS-98 (#766) -- Story arcs are not rebuilt nightly, editions can open with an empty lead, and teasers end with a relative link
Status: qa-passed (round 1, 2026-12-28; #766 stays open until the local branch lands)
Round: 1 / 3
Red commit: e65c16b225375950e9cf2f277605c8305e04af1d
Contract frozen: 2026-12-28

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given the scheduled extraction, when the six existing builders have run, then `build_story_arc_dags.py` runs last, once, in its own subprocess with `--daily-cap-usd 0.15` and a `--max-wall-seconds` below its subprocess timeout, and its failure or timeout is reported in the summary line without changing the exit code or the other builders' results. | test_ac1_* | yes |
| AC2 | unit | Given an edition whose first lead is a scrubbed stub (title, no body, points or prose) and a later lead with a body, when the edition is written, when `/edisi/{date}` renders a stored edition, and when the Telegram, WhatsApp and email texts render, then every lead with a body comes before every stub, both groups keep their order, and no lead, source link or `id` is lost. | test_written_edition_json_order, test_ac2_*, test_edisi_page_order, test_teaser_and_email_order (mixed, poin-only) | yes |
| AC3 | unit | Given an edition whose leads are all stubs or all have a body, when the same outputs render, then the lead order is unchanged. | same three order tests (all-stubs, all-bodied) | yes |
| AC4 | unit | Given `NEWSLETTER_WEB_BASE_URL` unset or blank, when the newsletter is delivered, then the Telegram, WhatsApp and email texts contain no `/edisi/` link and no "Baca edisi lengkap" line, one WARNING names the variable, and the exit code is unchanged; given `https://news.example/`, then each contains `https://news.example/edisi/<date>`. | test_ac4_* | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops98_acceptance.py -q`

## Out of scope
- `events.label`: NULL by design, since the nightly timeline makes no model call (SYS-259 AC4, #577).
- Public hosting, a value for `NEWSLETTER_WEB_BASE_URL`, or any `.env` change.
- The scrub rules and `scrub_edition_payload`'s lead order, which the SYS-348 tests pin.
- Arc precision, the judge prompt, the ADR-053 cap, and the builder's memory use.
- Rewriting stored editions or resending old teasers.
- The OPS-90 test assertions that pin exactly six builders gain the seventh, with a Dev-log note.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | AC2 | Teaser shows 4 leads (`TEASER_MAX_LEADS`); an edition of 5-8 leads (`POLICY_TODAY`) can leave a stub off the teaser, never off the edition. Same cap as before the fix; the teaser carries no source link or id. | noted |
| N2 | 1 | NIT | -- | `/edisi` archive and home preview read the stored first lead when there is no `hook` (`newsletter_pages.py:536`); the stored 12-18 and 12-26 editions have a hook. | noted |
| N3 | 1 | NIT | -- | PDF render does not reorder a stored pre-fix edition (`newsletter_pdf.py:926`); editions written from now are already ordered. | noted |
| N4 | 1 | NIT | -- | With `NUSARADAR_PUBLIC_SAFE=0` the edition JSON is reordered but the markdown is not; it matters only for a body-less lead without the scrub. | noted |

## QA log
- 2026-12-28 QA r1 (eb85005): PASS. Verify 30; sys348+ops90 72; tests/unit 7460 passed, 8 skipped (no .env); tamper diffs empty; mutants 27/28 killed, the survivor equivalent (the generic `except` still catches the timeout; a re-raising mutant was killed).
- verify-web smoke `--lang both` PASS (reports/verify-web/20261228-044937/verdict.json), web spend 0 -> 0, :8000 pid unchanged; private instance on the stored 12-18 / 12-26 editions renders the stub lead last (4,10,16,1 and 13,16,23,3).

## Dev log (newest first, 1-3 lines per session)
- 2026-12-28 dev (90f30ce): arc builder is 7th (timeout 1800 s, wall 1500 s); `bodied_leads_first` in public_safe applied at build, write, web, teaser and email; scrub order untouched; `_web_url` returns "" and warns. Verify 30, sys348+ops90 72, tests/unit 7460 passed / 8 skipped, verify-web smoke PASS (reports/verify-web/20261228-041628/verdict.json).
- Changed assertion: `test_ops90_acceptance.py` `EXPECTED_BUILDERS` gains `build_story_arc_dags.py` (both AC3 tests read it). Frozen OPS-98 test unchanged since e65c16b.
- Notes for QA: "body" = inti/what/prose/poin/mengapa_penting/why_it_matters; teasers show 4 leads, so with 5+ a stub can fall off the teaser (never off the edition); the `/edisi` index preview still reads the stored first lead when there is no hook (not in an AC); PDF not reordered at render (newly written editions already are).

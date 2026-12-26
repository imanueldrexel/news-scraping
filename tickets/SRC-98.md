# SRC-98 (#712) -- KOMPAS: stop saving external publications and government sources into articles.writer and re-evaluate SYS-329
Status: qa-held (ready-for-qa)
Held until: 2026-12-21 (AC2: post-deploy + owner-approved historical KOMPAS writer cleanup/re-crawl; run `venv\Scripts\python.exe scripts/eval_byline_normalization.py --seed 20261221 --sample 200`)
Round: 0 / 3
Red commit: 1ea861e
Contract frozen: 2026-12-20

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given saved `KOMPAS` HTML fixtures containing `div.read__credit__item` blocks with reporter (`Penulis`), editor (`Editor`), and external source (`Sumber`: e.g. `The Verge`, `Live Science`, `Disdik Bandung`) links, when running `KompasCrawler._get_reporter_from_text(soup)`, then reporter names are returned and external source/editor attributions are excluded. | `pytest tests/unit/test_src98_acceptance.py -q` (12 passed) + live read-only KOMPAS DOM check (4 URLs) + `check_crawlers.py --website KOMPAS` OK | yes |
| AC2 | live: venv\Scripts\python.exe scripts/eval_byline_normalization.py --seed 20261221 --sample 200 | Given the `KOMPAS` scraper fix and calibrated `judge_panel.py --task byline_norm`, when evaluating `n=200` promoted `journalist_profiles` on a fresh held-out seed, then one-sided 95% Wilson `LB >= 0.90` with `0` desk/wire leaks before unlocking `data/intel_eval/byline_norm_eligibility.json` (`profiles_enabled: true`). | Post-deploy HELD (coordinator-approved, $0 SumoPod spent): prod `newsaggregator` read-only has 43,615 KOMPAS articles, 4,864 (11.15%) non-empty `writer`, 94 KOMPAS profiles (87 `Sumber` + 7 `Editor`), `--dry-run --seed 20261221` shows 7/200 pre-fix KOMPAS leaks; `byline_norm_eligibility.json` stays locked at `profiles_enabled: false` until deploy + owner-approved historical KOMPAS writer cleanup/re-crawl. | held |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src98_acceptance.py -q`

## Out of scope
- Adding hardcoded foreign publication names (`Mothership`, `The Verge`, `UNIAN`, etc.) to `byline_normalizer.py` stoplists.
- Fixing body-leaked bylines in non-KOMPAS scrapers (`#657`, `#659`).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## QA log
- 2026-12-20 (QA Round 1, audited commit `cb89ea6`, Rule 12 HELD -- round not consumed): **VERDICT: HELD (AC2)**.
  - **Preconditions:** `#712` is `OPEN` with `status: ready-for-qa`. `scripts/ticket.py held` reports 3 due held tickets (`SYS-135 #312`, `SYS-326 #687`, `OPS-86 #691`).
  - **Tamper diff (`1ea861e..HEAD -- tests/unit/test_src98_acceptance.py`):** empty (0 lines changed).
  - **Scope diff (`dev..HEAD --stat`):** 3 files changed, `288 insertions(+), 9 deletions(-)` (`kompas_crawler.py`, `tests/unit/test_src98_acceptance.py`, `tickets/SRC-98.md`). `newscrawler/core/byline_normalizer.py` untouched, non-KOMPAS scrapers untouched, `data/intel_eval/byline_norm_eligibility.json` locked at `profiles_enabled: false`, `ticker_collisions.txt` diff empty, `git diff --check` exit `0`.
  - **Checks (verbatim):**
    - `scripts/ticket.py verify SRC-98`: `12 passed in 8.74s`
    - `pytest tests/unit/ -k "kompas or byline or src98" -q`: `52 passed, 6491 deselected, 1 warning in 17.77s`
    - `scripts/check_crawlers.py --website KOMPAS`: `KOMPAS OK money 35/14 151 3 3/3 (8295ch) 3.1` (`OK=1, FALLBACK=0, PARTIAL=0, BROKEN=0, ERROR=0`)
    - Full `tests/unit` (`NEWSLETTER_FORMAT=v1`): `38 failed, 6497 passed, 8 skipped, 30 warnings in 674.15s` — all 38 are the known legacy v1 newsletter dotenv-reload failures across 9 files; standalone 9-file rerun with `NEWSLETTER_FORMAT=v1`: `229 passed in 5.52s` (`0` other failures).
  - **Live read-only KOMPAS DOM check (6 URLs):** `Penulis` kept (`['Ahmad Naufal Dzulfaroh']` on `www.kompas.com/tren`), legacy `read__credit__item` `Editor` (`Ferril Dennys`) excluded (`[]`), legacy `read__credit__item` `Sumber` (`Popular Science`) excluded (`[]`), modern `credit-title` `Editor` (`Yudha Pratomo`) and `Tim Redaksi` excluded (`[]`).
  - **Isolated `%TEMP%` mutation kills:** `8/8` killed (`M1_drop_legacy_role_guard` 11 failed, `M2_allow_sumber_role` 9 failed, `M3_allow_editor_role` 4 failed, `M4_fail_open_unlabeled` 1 failed, `M5_drop_inline_text_label` 1 failed, `M6a_drop_modern_credit_title` 1 failed, `M6b_drop_modern_role_guard` 1 failed, `M7_drop_dedup` 1 failed); temp dir deleted (`exists=False`).
  - **AC1:** PASS. **AC2:** HELD (post-deploy + owner-approved historical `KOMPAS` writer cleanup/re-crawl). Read-only `scripts/eval_byline_normalization.py --dry-run --seed 20261221 --sample 200`: `DRY-RUN OK: seed=20261221 sampled=200/200 pool_individual=2637 desk_or_wire=521 programmatic_desk_leaks=0 anchors=40 (failing=20) guide_sha256=7de5f64f064c spend=$0.0000`. **Findings:** 0 BLOCKER, 0 FOLLOW-UP, 0 NIT.

- 2026-12-22 (QA Round 2, audited commit `42ba0f6`, issuecomment-7970900459): **VERDICT: PASS**. AC2 live eval seed 20261221: `199/200`, Wilson `LB 0.9779`, `0` desk/wire leaks, spend `$0.0533`, after production `KOMPAS` writer cleanup.
- 2026-12-23 (owner-approved e2183): unlocked `data/intel_eval/byline_norm_eligibility.json` (`profiles_enabled: true`, result seed 20261221, guide_sha256 `7de5f64f064c`); `is_byline_profiles_enabled()` returns True; no web callers yet so no `:8000` restart needed.

## Dev log (newest first, 1-3 lines per session)
- 2026-12-20: Filtered `KompasCrawler._get_reporter_from_text` by credit role (`div.read__credit__item` + modern `div.credit-title`), keeping only reporter/`Penulis` credits and dropping `Sumber`, `Editor`, `Tim Redaksi`, and unlabeled items; verified 12/12 AC1 tests, 52 targeted tests, live KOMPAS DOM (4 pages), `check_crawlers.py --website KOMPAS` OK before/after, and full `tests/unit` (6497 passed + 229/229 standalone 9-file v1 rerun, 0 other failures).
- 2026-12-20: Pre-spend read-only prod check showed 43,615 KOMPAS articles / 4,864 (11.15%) non-empty writer / 94 KOMPAS profiles (87 `Sumber` + 7 `Editor`) and 7/200 pre-fix KOMPAS leaks on `--dry-run --seed 20261221`; coordinator approved marking AC2 post-deploy HELD at `$0` spend with `data/intel_eval/byline_norm_eligibility.json` locked at `profiles_enabled: false`.

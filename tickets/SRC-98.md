# SRC-98 (#712) -- KOMPAS: stop saving external publications and government sources into articles.writer and re-evaluate SYS-329
Status: ready-for-qa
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

## Dev log (newest first, 1-3 lines per session)
- 2026-12-20: Filtered `KompasCrawler._get_reporter_from_text` by credit role (`div.read__credit__item` + modern `div.credit-title`), keeping only reporter/`Penulis` credits and dropping `Sumber`, `Editor`, `Tim Redaksi`, and unlabeled items; verified 12/12 AC1 tests, 52 targeted tests, live KOMPAS DOM (4 pages), `check_crawlers.py --website KOMPAS` OK before/after, and full `tests/unit` (6497 passed + 229/229 standalone 9-file v1 rerun, 0 other failures).
- 2026-12-20: Pre-spend read-only prod check showed 43,615 KOMPAS articles / 4,864 (11.15%) non-empty writer / 94 KOMPAS profiles (87 `Sumber` + 7 `Editor`) and 7/200 pre-fix KOMPAS leaks on `--dry-run --seed 20261221`; coordinator approved marking AC2 post-deploy HELD at `$0` spend with `data/intel_eval/byline_norm_eligibility.json` locked at `profiles_enabled: false`.

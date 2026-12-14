# SRC-88 (#655) -- KATADATA: register katadata.co.id -- 7 hard-news sections; info/infografik/podcast denied; indepth/opini denied by category
Status: in-qa
Round: 0 / 3
Red commit: 3fb28d2
Contract frozen: 2026-12-15

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a saved copy of the 40-child index, when `_get_branches` then `drop_soft_branches` run, then: the listed keys are the 13 sections and the kept keys are exactly the 7 above; `info`, `infografik` and `podcast` are dropped as soft, along with the 3 vocabulary leaves; no `_images`, `_web` or `_video` child is a key, and no key is a URL; KATADATA is in `WebsiteName`, `URL`, `CRAWLER_DICT`, `__main__.HEALTHY` and `OUTLET_NAMES`, and `validate_website_name` returns it. | tests/unit/test_src88_acceptance.py::test_ac1_* (4) | no |
| AC2 | unit | Given 3 saved article pages (berita, finansial, digital) and a saved `indepth` sitemap, when the crawler extracts them, then: `_get_reporter_from_text` returns the name without "Oleh"; `published_at` equals the sitemap instant, at +07:00; an `indepth/opini` entry's category is `indepth/opini`, which `category_gate` denies; an `indepth/telaah` entry's category is not denied. | tests/unit/test_src88_acceptance.py::test_ac2_* (13) | no |
| AC3 | live: `venv\Scripts\python.exe scripts/check_crawlers.py --website KATADATA --sample-size 3` | Given prod after the merge, then the status is OK or FALLBACK, branches=7, soft_branches=6, links listed > 0 and all 3 samples have text. `scripts/experiments/probe_branch_scope.py --website KATADATA --fail-on-url-keys` exits 0. | owner merge, then the live commands; branch run and the branches=7 note in the Dev log | no |
| AC4 | run: 1 | Given the first scheduled crawl after the merge, then KATADATA's `crawl_log` row is `completed` with `article_count` > 0, and every other source's row keeps its previous status. | first scheduled crawl after the merge | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src88_acceptance.py tests/unit/test_website_name_validation.py -q`

## Out of scope
- Katadata's databoks/data products; The `_web` and `_images` sitemaps; Retiring the stale `cek-data` leaf; The paywall question (no gate seen); Backfill.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-15 AC3 wording, owner's call (only the owner changes an AC): `check_crawlers` `branches` counts LISTED sections, so it reads branches=13, soft_branches=6 (13 - 6 = 7 crawled). "branches=7" cannot be printed while AC1 lists 13 keys and soft_branches=6.
- 2026-12-15 health, before: `Unknown outlet(s): KATADATA` (new source). After, on the branch: `KATADATA OK ekonomi-hijau 13/6 links 100 DTOs 3 detail 3/3 (3924ch)`; probe_branch_scope --fail-on-url-keys exit 0 (7 crawled, 0 keyed by URL).
- 2026-12-15 dev: red 3fb28d2, fix f341ad2. Trafilatura is the extractor (ticket evidence), so KATADATA joins `TRAFILATURA_FIRST` in tests/unit/test_primary_extractor.py (DBT-05 fleet list; the only edit to an older test). Its bodies usually start with the headline line.
- 2026-12-15 handoff at f341ad2: ticket.py verify SRC-88 31 passed rc 0; tests/unit 5882 passed, 7 skipped; repo_rules.check_all [].

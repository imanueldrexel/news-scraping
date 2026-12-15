# SRC-88 (#655) -- KATADATA: register katadata.co.id -- 7 hard-news sections; info/infografik/podcast denied; indepth/opini denied by category
Status: qa-passed
Round: 1 / 3 (2026-12-15 final AC4 check: PASS)
Red commit: 3fb28d2
Contract frozen: 2026-12-15

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a saved copy of the 40-child index, when `_get_branches` then `drop_soft_branches` run, then: the listed keys are the 13 sections and the kept keys are exactly the 7 above; `info`, `infografik` and `podcast` are dropped as soft, along with the 3 vocabulary leaves; no `_images`, `_web` or `_video` child is a key, and no key is a URL; KATADATA is in `WebsiteName`, `URL`, `CRAWLER_DICT`, `__main__.HEALTHY` and `OUTLET_NAMES`, and `validate_website_name` returns it. | tests/unit/test_src88_acceptance.py::test_ac1_* (4) | yes |
| AC2 | unit | Given 3 saved article pages (berita, finansial, digital) and a saved `indepth` sitemap, when the crawler extracts them, then: `_get_reporter_from_text` returns the name without "Oleh"; `published_at` equals the sitemap instant, at +07:00; an `indepth/opini` entry's category is `indepth/opini`, which `category_gate` denies; an `indepth/telaah` entry's category is not denied. | tests/unit/test_src88_acceptance.py::test_ac2_* (13) | yes |
| AC3 | live: `venv\Scripts\python.exe scripts/check_crawlers.py --website KATADATA --sample-size 3` | Given prod after the merge, then the status is OK or FALLBACK, branches=13, soft_branches=6, links listed > 0 and all 3 samples have text. `scripts/experiments/probe_branch_scope.py --website KATADATA --fail-on-url-keys` exits 0. | owner merge, then the live commands; branch run and the branches=7 note in the Dev log | yes (QA post-merge, dev 35433e1) |
| AC4 | run: 1 | Given the first scheduled crawl after the merge, then KATADATA's `crawl_log` row is `completed` with `article_count` > 0, and every other source's row keeps its previous status. | first scheduled crawl after the merge | yes (QA 2026-12-15, 19:00 WIB crawl) |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src88_acceptance.py tests/unit/test_website_name_validation.py -q`

## Out of scope
- Katadata's databoks/data products; The `_web` and `_images` sitemaps; Retiring the stale `cek-data` leaf; The paywall question (no gate seen); Backfill.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| F1 | 1 | FOLLOW-UP | none (no AC names it) | SRC-94 (#662): the body opens with the article's headline, 3/3 saved pages; `tests/qa/qa_20261215/test_qa_src88_followups.py` 3 fail, 3 controls pass | filed |
| N1 | 1 | NIT | none | mutant `PRIMARY_EXTRACTOR = "site"` survives Verify; `tests/unit/test_primary_extractor.py` turns red on it (2 failed) | noted |
| N2 | 1 | NIT | none | `scripts/backfill_missing_articles.py` `DEFAULT_WEBSITES` does not list KATADATA (manual tool; backfill is out of scope) | noted |

## QA audit 1 (2026-12-15, pre-merge, audited c119a15) -- VERDICT: HELD (AC3, AC4)

Round not consumed (rule 12). No source or acceptance test edited. No database write; the :8000 server was not touched.

| Check | Result |
|---|---|
| `ticket.py verify SRC-88` | 31 passed, rc 0 |
| `tests/unit` | 5882 passed, 7 skipped, 0 failed; `tests/integration` not run (no DB code or migration changed) |
| `repo_rules.check_all('.')` (`newscrawler.tools.repo_rules`) | `[]` |
| Tampering, `3fb28d2..HEAD` on the acceptance test | empty diff |
| Out of scope | pass: only news sitemaps read, `cek-data` kept, no paywall gate, no backfill. The one older-test edit adds KATADATA to `TRAFILATURA_FIRST` (in the Dev log, nothing weakened) |
| AC1 | pass: index 40 children, 13 listed, 7 kept, soft = info, infografik, podcast, lifestyle, video, foto; no URL key; `validate_website_name` returns KATADATA |
| AC2 | pass: reporters without "Oleh"; `published_at` = sitemap instant +07:00; `indepth/opini` denied (84 entries), `telaah` (15) not; bodies 2,101-3,429 chars, no encoding damage, only the two app/WhatsApp promo lines left out |
| Mutants (scratch `git archive` copy; Verify control 31 passed after) | 18 of 19 red: web/video child keyed, URL key, no soft deny, podcast undenied, cek-data over-denied, 4 registrations removed, wrong index URL, "Oleh" kept, no reporter dedupe, 3 category forms, `published_at` dropped or in UTC, base `_get_link`. Survivor: N1 |
| AC3 on the branch (not the AC's "prod after the merge") | `check_crawlers` KATADATA OK, branches=13, soft_branches=6, 100 links, 3/3 (3924ch); `probe_branch_scope --fail-on-url-keys` rc 0 (7 crawled, 0 keyed by URL) |
| AC3, AC4 | held: need the merge |

**Owner decision before AC3 can pass:** AC3 says `branches=7`, but `check_crawlers` counts LISTED sections (`len(raw_branches)`), so it prints 13 while AC1 requires 13 listed keys and 6 soft. 13 - 6 = 7 are crawled. QA does not reword an AC.

Next QA: after the owner's merge and wording call, run the AC3 live commands; after the first scheduled crawl, read `crawl_log` for AC4.

## QA final AC4 -- PASS, 2026-12-15, audited 8dd52b8 (dev, nothing pushed)

Run source: `logs/scheduled_crawl_2026-12-15_1900.log` (19:00-20:21 WIB, `SUMMARY: 32 sources`, 31 crawled, TEMPO skipped by SRC-56) and read-only `crawl_log` (UTC rows started 12:0x-13:2x). No source or test edited; no database write; `:8000` untouched.
- AC4: `KATADATA` `crawl_log` sitemap 678 / full_text 502; both rows `completed`, `article_count` 502 > 0. Log: no 429 or error lines; 6 soft branches dropped before listing (SRC-35).
- Every other source keeps its previous status: all 30 other crawled sources have the same status as in their previous run (29 `completed` on both rows) (2026-12-15 00:xx UTC / 07:03 WIB). KUMPARAN `sitemap` `failed` (`sitemap index did not load: SSLError after 3 retries`) is pre-existing: it failed at 00:07 UTC too. TEMPO skipped (SRC-56), pre-existing.
- Checks at 8dd52b8: `ticket.py verify SRC-88` all green (counts in the report), `repo_rules.check_all('.') == []`. AC1-AC3 pass (ledger above); no open blocker.

VERDICT: PASS

## Dev log (newest first, 1-3 lines per session)
- 2026-12-15 AC3 wording, owner's call (only the owner changes an AC): `check_crawlers` `branches` counts LISTED sections, so it reads branches=13, soft_branches=6 (13 - 6 = 7 crawled). "branches=7" cannot be printed while AC1 lists 13 keys and soft_branches=6.
- 2026-12-15 health, before: `Unknown outlet(s): KATADATA` (new source). After, on the branch: `KATADATA OK ekonomi-hijau 13/6 links 100 DTOs 3 detail 3/3 (3924ch)`; probe_branch_scope --fail-on-url-keys exit 0 (7 crawled, 0 keyed by URL).
- 2026-12-15 dev: red 3fb28d2, fix f341ad2. Trafilatura is the extractor (ticket evidence), so KATADATA joins `TRAFILATURA_FIRST` in tests/unit/test_primary_extractor.py (DBT-05 fleet list; the only edit to an older test). Its bodies usually start with the headline line.
- 2026-12-15 handoff at f341ad2: ticket.py verify SRC-88 31 passed rc 0; tests/unit 5882 passed, 7 skipped; repo_rules.check_all [].

## QA post-merge AC3 -- HELD (AC4), 2026-12-15, audited 35433e1

Round not consumed (rule 12). No source or test edited; no database write; :8000 and Qdrant untouched. Audited dev 35433e1 (merged). Offline: no conflict markers, acceptance tamper diff empty, `ticket.py verify` 31 passed, `repo_rules.check_all('.') == []`, NEWS_L1/NEWS_L2 absent, tree clean.
- AC3 on dev with the owner-amended counts (#655 reads branches=13, soft_branches=6): `KATADATA OK ekonomi-hijau 13/6 links 100 DTOs 3 detail 3/3 (4414ch)`; probe exit 0 (`13 listed, 6 soft, 7 crawled, 0 keyed by URL`).
- AC4 HELD: first scheduled crawl after the merge (tonight 19:00 WIB). Held until: 2026-12-15.

VERDICT: HELD (AC4)

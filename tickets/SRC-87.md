# SRC-87 (#654) -- IDNFINANCIALS: register idnfinancials.com -- sitemap-news-id.xml only, 0 non-Indonesian entries
Status: qa-passed
Round: 1 / 3 (2026-12-15 final AC4 check: PASS)
Red commit: 75f5ea0 (test fixes e01bd8f, see Dev log)
Contract frozen: 2026-12-14

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a saved copy of the 63-child index, when `_get_branches` then `drop_soft_branches` run, then: the key set is exactly `{news}`, pointing at `sitemap-news-id.xml`; no other language, video, company, main or archive child is a key, and no key is a URL; parsing the saved `-id` sitemap yields 45 entries, all with an `/id/` URL; IDNFINANCIALS is in `WebsiteName`, `URL`, `CRAWLER_DICT`, `__main__.HEALTHY` and `OUTLET_NAMES`, and `validate_website_name` returns it. | tests/unit/test_src87_acceptance.py::test_ac1_* (3) | yes |
| AC2 | unit | Given 3 saved `/id/news/` pages, when the crawler extracts them, then: the body has no repeated headline; the body's last line ends at the sentence, without "(DH)" or "(KR)"; `_get_reporter_from_text` returns ["Ramdhani Pratama"]; `published_at` equals the sitemap instant, at +07:00. | tests/unit/test_src87_acceptance.py::test_ac2_* (16) | yes |
| AC3 | live: `venv\Scripts\python.exe scripts/check_crawlers.py --website IDNFINANCIALS --sample-size 3` | Given prod after the merge, then the status is OK or FALLBACK, branches=1, soft_branches=0, links listed > 0, all 3 samples have text, and every sampled URL contains `/id/`. `scripts/experiments/probe_branch_scope.py --website IDNFINANCIALS --fail-on-url-keys` exits 0. | owner merge, then the live command; branch run in the Dev log | yes (QA post-merge, dev 35433e1) |
| AC4 | run: 1 | Given the first scheduled crawl after the merge, then IDNFINANCIALS's `crawl_log` row is `completed` with `article_count` > 0, and every other source's row keeps its previous status. | first scheduled crawl after the merge | yes (QA 2026-12-15, 19:00 WIB crawl) |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src87_acceptance.py tests/unit/test_website_name_validation.py -q`

## Out of scope
- The English and other-language editions; Company profile pages; Videos; The yearly archives (backfill); IDX ticker linking (ADR-037).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| F1 | 1 | FOLLOW-UP | none (no AC names this form) | SRC-90 (#657): `_get_whole_text` keeps "(DH/MT)"; "(DH)" control is stripped. Live: 1 of 76 articles (`/id/news/73158/`) | filed |
| N1 | 1 | NIT | none | mutant `recursive=False` -> `True` survives Verify: the direct-children filter is not pinned by a test | noted |
| N2 | 1 | NIT | none | mutant dropping the `_get_link` override (base adds `?page=all`) survives Verify | noted |
| N3 | 1 | NIT | none | `scripts/backfill_missing_articles.py` `DEFAULT_WEBSITES` does not list IDNFINANCIALS (manual tool) | noted |

## QA audit 1 (2026-12-14, pre-merge, audited 5a0b630) -- VERDICT: HELD (AC3, AC4)

Round not consumed (rule 12). No source or test file edited. No database write; the :8000 server was not touched.

| Check | Result |
|---|---|
| `ticket.py verify SRC-87` | 33 passed, rc 0 |
| `tests/unit` (`QDRANT_URL=http://127.0.0.1:1`) | 5885 passed, 6 skipped, 0 failed |
| `repo_rules.check_all('.')` | `[]` |
| Tampering, `75f5ea0..HEAD` on the acceptance test | only e01bd8f (`dataclasses.replace`, its import, `> 1000` -> `> 700`), in the Dev log; no AC weakened; fixtures unchanged since red |
| Out of scope | pass: one crawler, five registrations, fixtures, test, ledger |
| AC1 | pass: Verify tests; live index gives 1 branch `news`, 0 soft, 0 URL keys; 78 listed, all `/id/` |
| AC2 | pass: Verify tests; live, 76 of 78 listed articles fetched (2 HTTP 404: 73206, 73174), all with a body and a reporter |
| Mutants (scratch copy, control 33 passed before and after) | 12 of 14 red: all-children branches, English sitemap, no site extractor, initials kept, first page block only, lists skipped, promo kept, no reporter, naive `published_at`, HEALTHY / OUTLET_NAMES / CRAWLER_DICT removed. Survivors: N1, N2 |
| AC3 on the branch (not the AC's "prod after the merge") | `check_crawlers` IDNFINANCIALS OK, 1/0, 78 links, 3/3 (3662ch), rc 0; `probe_branch_scope --fail-on-url-keys` rc 0 |
| AC3, AC4 | held: need the merge |

Next QA: after the owner merges, run the AC3 live commands; after the first scheduled crawl, read `crawl_log` for AC4.

## QA final AC4 -- PASS, 2026-12-15, audited 8dd52b8 (dev, nothing pushed)

Run source: `logs/scheduled_crawl_2026-12-15_1900.log` (19:00-20:21 WIB, `SUMMARY: 32 sources`, 31 crawled, TEMPO skipped by SRC-56) and read-only `crawl_log` (UTC rows started 12:0x-13:2x). No source or test edited; no database write; `:8000` untouched.
- AC4: `IDNFINANCIALS` `crawl_log` sitemap 120 / full_text 115; both rows `completed`, `article_count` 115 > 0. Log: no 429 or error lines.
- Every other source keeps its previous status: all 30 other crawled sources have the same status as in their previous run (29 `completed` on both rows) (2026-12-15 00:xx UTC / 07:03 WIB). KUMPARAN `sitemap` `failed` (`sitemap index did not load: SSLError after 3 retries`) is pre-existing: it failed at 00:07 UTC too. TEMPO skipped (SRC-56), pre-existing.
- Checks at 8dd52b8: `ticket.py verify SRC-87` all green (counts in the report), `repo_rules.check_all('.') == []`. AC1-AC3 pass (ledger above); no open blocker.

VERDICT: PASS

## Dev log (newest first, 1-3 lines per session)
- 2026-12-14 test fix e01bd8f (rule 10; coordinator approved, run_effae394dbf8): (1) `_details` assigned `sitemap_id` on the frozen SitemapDTO, so every page test raised FrozenInstanceError; now `dataclasses.replace`. (2) the body-length guard was `> 1000`, above 73162's whole body (889 chars); now `> 700`. Two assertion-setup lines and an import; no AC changed.
- 2026-12-14 dev: red 75f5ea0, fix 86741f5. AC2's 3 pages are single-author Ramdhani Pratama pages and all end "(DH)"; "(KR)" is covered by 73205 (another reporter). sitemap-news-id held 77 entries at 23:00 WIB; the fixture is trimmed to the newest 45.
- 2026-12-14 health on the branch (new source, no "before"): `IDNFINANCIALS OK news 1/0 links 77 DTOs 3 detail 3/3 (3662ch)`; probe_branch_scope --fail-on-url-keys exit 0.
- 2026-12-14 seen, not handled: `curl` with the same NewsAggregatorBot/1.0 got a Cloudflare 403 challenge on 14/14 article pages while the crawler's `requests` got 200; 1 of 30 sampled sitemap URLs (73206) answered 404; robots.txt says model training is not permitted (it blocks AI-training bots by name, not ours).
- 2026-12-14 handoff at 86741f5: ticket.py verify SRC-87 33 passed rc 0 (also with CRLF fixtures); tests/unit 5885 passed, 6 skipped, 0 failed (QDRANT_URL=http://127.0.0.1:1); repo_rules.check_all [].

## QA post-merge AC3 -- HELD (AC4), 2026-12-15, audited 35433e1

Round not consumed (rule 12). No source or test edited; no database write; :8000 and Qdrant untouched. Audited dev 35433e1 (merged). Offline: no conflict markers, acceptance tamper diff empty, `ticket.py verify` 33 passed, `repo_rules.check_all('.') == []`, NEWS_L1/NEWS_L2 absent, tree clean.
- AC3 on dev: `IDNFINANCIALS OK news 1/0 links 112 DTOs 3 detail 3/3 (1809ch)`; probe exit 0 (`1 listed, 0 soft, 1 crawled, 0 keyed by URL`). `/id/`: an in-process read-only listing fetch showed 112/112 listed links contain `/id/`; samples `/id/news/73199/...`, `/id/news/73180/...`, `/id/news/73162/...`.
- AC4 HELD: first scheduled crawl after the merge (tonight 19:00 WIB). Held until: 2026-12-15.

VERDICT: HELD (AC4)

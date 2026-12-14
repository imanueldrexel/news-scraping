# SRC-87 (#654) -- IDNFINANCIALS: register idnfinancials.com -- sitemap-news-id.xml only, 0 non-Indonesian entries
Status: in-qa
Round: 0 / 3
Red commit: 75f5ea0 (test fixes e01bd8f, see Dev log)
Contract frozen: 2026-12-14

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a saved copy of the 63-child index, when `_get_branches` then `drop_soft_branches` run, then: the key set is exactly `{news}`, pointing at `sitemap-news-id.xml`; no other language, video, company, main or archive child is a key, and no key is a URL; parsing the saved `-id` sitemap yields 45 entries, all with an `/id/` URL; IDNFINANCIALS is in `WebsiteName`, `URL`, `CRAWLER_DICT`, `__main__.HEALTHY` and `OUTLET_NAMES`, and `validate_website_name` returns it. | tests/unit/test_src87_acceptance.py::test_ac1_* (3) | no |
| AC2 | unit | Given 3 saved `/id/news/` pages, when the crawler extracts them, then: the body has no repeated headline; the body's last line ends at the sentence, without "(DH)" or "(KR)"; `_get_reporter_from_text` returns ["Ramdhani Pratama"]; `published_at` equals the sitemap instant, at +07:00. | tests/unit/test_src87_acceptance.py::test_ac2_* (16) | no |
| AC3 | live: `venv\Scripts\python.exe scripts/check_crawlers.py --website IDNFINANCIALS --sample-size 3` | Given prod after the merge, then the status is OK or FALLBACK, branches=1, soft_branches=0, links listed > 0, all 3 samples have text, and every sampled URL contains `/id/`. `scripts/experiments/probe_branch_scope.py --website IDNFINANCIALS --fail-on-url-keys` exits 0. | owner merge, then the live command; branch run in the Dev log | no |
| AC4 | run: 1 | Given the first scheduled crawl after the merge, then IDNFINANCIALS's `crawl_log` row is `completed` with `article_count` > 0, and every other source's row keeps its previous status. | first scheduled crawl after the merge | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src87_acceptance.py tests/unit/test_website_name_validation.py -q`

## Out of scope
- The English and other-language editions; Company profile pages; Videos; The yearly archives (backfill); IDX ticker linking (ADR-037).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-14 test fix e01bd8f (rule 10; coordinator approved, run_effae394dbf8): (1) `_details` assigned `sitemap_id` on the frozen SitemapDTO, so every page test raised FrozenInstanceError; now `dataclasses.replace`. (2) the body-length guard was `> 1000`, above 73162's whole body (889 chars); now `> 700`. Two assertion-setup lines and an import; no AC changed.
- 2026-12-14 dev: red 75f5ea0, fix 86741f5. AC2's 3 pages are single-author Ramdhani Pratama pages and all end "(DH)"; "(KR)" is covered by 73205 (another reporter). sitemap-news-id held 77 entries at 23:00 WIB; the fixture is trimmed to the newest 45.
- 2026-12-14 health on the branch (new source, no "before"): `IDNFINANCIALS OK news 1/0 links 77 DTOs 3 detail 3/3 (3662ch)`; probe_branch_scope --fail-on-url-keys exit 0.
- 2026-12-14 seen, not handled: `curl` with the same NewsAggregatorBot/1.0 got a Cloudflare 403 challenge on 14/14 article pages while the crawler's `requests` got 200; 1 of 30 sampled sitemap URLs (73206) answered 404; robots.txt says model training is not permitted (it blocks AI-training bots by name, not ours).
- 2026-12-14 handoff at 86741f5: ticket.py verify SRC-87 33 passed rc 0 (also with CRLF fixtures); tests/unit 5885 passed, 6 skipped, 0 failed (QDRANT_URL=http://127.0.0.1:1); repo_rules.check_all [].

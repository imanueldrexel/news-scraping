# SRC-47 (#157) -- OKEZONE: articles on soft hosts (bola, sports, women, celebrity) listed through kept feeds are stored under the feed's name and reach the probe
Status: in-qa
Round: 0 / 3
Red commit: e1cc8c1
Contract frozen: 2026-11-21

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given an OKEZONE entry listed under `www/news` whose `<loc>` host is `bola.okezone.com` (and likewise `sports`, `women`, `celebrity`), when `_scrape` reads it, then its `category` is the host label and `category_gate(category, "OKEZONE")` returns `deny`. | tests/unit/test_src47_acceptance.py::test_ac1_soft_host_entry_is_stored_under_its_host_and_denied | yes |
| AC2 | unit | Given entries under the same branch on `news.okezone.com`, `economy.okezone.com` and `www.okezone.com`, when they are read, then their `category` is the branch name, as it is today. | tests/unit/test_src47_acceptance.py::test_ac2_news_hosts_keep_the_branch_name | yes |
| AC3 | run: 1 | Given the first scheduled crawl after the merge, when QA selects the OKEZONE rows it listed on `bola\|sports\|women\|celebrity` hosts, then each has `category` = its host label, `crawl_status = 'rejected_filter'` and no `articles` row. | QA, first scheduled crawl after the merge | no (waits on run) |
| AC4 | live: `venv\Scripts\python.exe scripts/check_crawlers.py --website OKEZONE --sample-size 2` | Given the change, when the check runs, then OKEZONE is healthy. | check_crawlers.py --website OKEZONE: exit 0, STALE (sampled branch economy/inspirasibisnis 11 days old; same at HEAD on 11-19/20/21 -> OPS-52 #493) | QA decides |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src47_acceptance.py -q`

## Out of scope
- `foto` / `video` hosts (61 URLs): `category_gate` leaves them to the probe, and galleries are decided by measuring the body (SRC-45). After this ticket OKEZONE is at about 2.7%.
- IDXCHANNEL `idxc-live` (SRC-64); DETIK, SINDONEWS and BERITASATU (under 5% on 2026-10-06).
- Re-settling or deleting OKEZONE rows already stored or saved.
- A fleet-wide URL-section rule (the `foto-1` trap, comment of 2026-09-23).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-11-21 dev: ac68af9 `OkezoneCrawler._get_branch_name_from_url` returns the host label only when `category_gate(host, "OKEZONE")` denies it, else None (branch name kept). Verify 7 passed; tests/unit 4585 passed, 4 failed = SRC-42's parked red tests. AC4 STALE is pre-existing (OPS-52 #493).

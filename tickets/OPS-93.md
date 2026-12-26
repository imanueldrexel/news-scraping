# OPS-93 (#722) -- fast_lane --once cycle never completes across the 5 originators: KONTAN redirect crash, no per-source isolation, O(n^2) story matching (DETIK), DETIK branch-key collisions
Status: qa-passed (round 1, 2026-12-23)
Round: 1 / 3
Red commit: 75819d8
Contract frozen: 2026-12-22

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given http_fetch where requests.get raises urllib3 LocationParseError (and, separately, any other non-RequestException), when it is called, then it returns a FetchResult with status_code 0 and a non-empty error, and raises nothing. | test_ac1_* | yes |
| AC2 | unit | Given a FastLanePoller over the 5 sources whose KONTAN poll raises RuntimeError, when run_once runs, then it returns normally, the other 4 sources' items reach the store, the summary names KONTAN as failed, and the JSONL log still gets the events and cycle_summary. | test_ac2_* | yes |
| AC3 | unit | Given 25,000 synthetic items with distinct headlines from one source, when InMemoryFastLaneStore.save_items runs, then it finishes in under 20 s and story merges at Jaccard >= 0.45 within 24h match the current find_matching_story result on a frozen 200-item fixture. | test_ac3_* | yes |
| AC4 | unit | Given a frozen DETIK index fixture where `news.detik.com/berita/` and `oto.detik.com/berita/` both list sitemap_news, when parse_sitemap_index runs, then both URLs are returned (261 of 261 on the 2026-12-22 fixture). | test_ac4_* | yes |
| AC5 | live: venv\Scripts\python.exe scripts/run_fast_lane_poller.py --once --dry-run --log-path %TEMP%\ops93.jsonl | Given the 5 live originators, when one dry-run cycle runs, then it exits 0 within 300 s, sources_polled lists all 5, failed sources is 0, and 0 DB connections are opened. | live 2026-12-22: exit 0, 126 s, 5/5 sources, failed 0, 0 DB conns, peak RSS 108 MB | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops93_acceptance.py -q`

## Out of scope
- #691's frozen ACs and `tests/unit/test_ops86_acceptance.py` (unchanged; AC3 there is still checked by check_fast_lane_lag.py).
- Parallelising branch fetches or trimming DETIK's 243 branches (100 s per cycle is under the 300 s cadence).
- Redirect-host repair for KONTAN `pressrelease` (one dead branch may stay a per-URL error).
- Any write to `newsaggregator`, the `.scheduled_crawl.lock`, or the corpus tables.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-22 dev: Red 75819d8. http_fetch catches Exception; run_once isolates per-source failures (`failed_sources` in summary + `source_failed` event); exact inverted-index StoryIndex (probe rarest |A|-ceil(t|A|)+1 tokens, exact Jaccard, same tie order) used by in-memory and Postgres stores (mismatches 0 vs brute force over 12k random probes; 25k items 3.8 s); DETIK branch key is now host/path (DETIK `category` is now host/path). Live: 27,003 items seen (KONTAN 44 fetches/2 non-200, DETIK 246, ANTARANEWS 5, CNBC 11, BBT 7).

## QA log
- 2026-12-23 QA round 1 -- PASS. Held queue due (unrelated): OPS-86 (#691), SRC-98 (#712).
  - Tamper: `git diff 75819d8..HEAD -- tests/unit/test_ops93_acceptance.py` empty; `git diff dev..HEAD -- tests/unit/test_ops86_acceptance.py` empty. Diff touches only fast_lane.py, run_fast_lane_poller.py, ledger; no ML imports, no `.scheduled_crawl.lock`, no .env/venv tracked.
  - Suites: verify OPS-93 8 passed; ops86+ops93 unit 15 passed; tests/integration/test_ops86_integration.py 2 passed; tests/unit 6876 passed, 8 skipped, 0 failed.
  - AC1-AC4: PASS (acceptance tests green). StoryIndex vs find_matching_story: 0 mismatches over 3,000 random sequential probes (721 hits); same index used by InMemory and Postgres stores (tie order and 24h window identical by code review).
  - AC5 live: exit 0, 129 s, sources_polled all 5, failed_sources [], 0 source_failed events, dry-run path never calls _connect_db (0 DB conns), rss_mb 105.34 (end-of-cycle RSS reported by the poller, not a sampled peak); items_seen 26,412; per-source events KONTAN 44, DETIK 246, ANTARANEWS 5, CNBC 11, BLOOMBERGTECHNOZ 7. Log deleted.
  - Mutants (copy in %TEMP%, deleted): 9/11 killed. Killed: http_fetch narrowed to RequestException, empty error, per-source isolation removed, failed_sources dropped from summary, 24h window dropped, rarest-1-token probe, brute-force store revert (timeout), tie order last-wins, DETIK key revert.
- NITs (not filed): (1) mutant renaming the `source_failed` event survived -- no test asserts that event name; (2) mutant raising StoryIndex default threshold 0.45->0.5 survived -- the frozen fixture has no pair with Jaccard in [0.45,0.5).

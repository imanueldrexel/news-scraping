# SRC-42 (#145) -- SINDONEWS `kalam` and JPNN `ramadan` carry haji operations and mudik logistics (news by the rubric) but are denied as religion/holiday verticals at both branch and category level
Status: qa-passed
Round: 1 / 3
Red commit: 1bdc785
Contract frozen: 2026-11-21

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given the shipped lists, when they are checked, then `Crawler.is_soft_branch` is `False` for `kalam` and `ramadan`, and neither `category_gate("kalam", "SINDONEWS")` nor `category_gate("ramadan", "JPNN")` is `deny`. | `tests/unit/test_src42_acceptance.py::test_ac1_kalam_and_ramadan_are_not_soft_branches`, `test_ac1_kalam_and_ramadan_are_not_category_denied` | yes (QA 11-21: passed; 4 mutants putting kalam/ramadan back on either list -> red) |
| AC2 | unit | Given the shipped lists, when they are checked, then `category_gate("ramadan", s)` is `deny` and the source's crawler drops a `ramadan` branch, for `s` in MEDIAINDONESIA and INEWS, and `category_gate("religi", s)` is `deny` for every registered source. | `tests/unit/test_src42_acceptance.py::test_ac2_ramadan_stays_denied_where_it_is_soft`, `test_ac2_religi_is_denied_for_every_source` | yes (QA 11-21: passed; MEDIAINDONESIA leaf emptied / crawler deny removed / INEWS ramadan removed -> red) |
| AC3 | run: 1 | Given the first scheduled crawl after the merge, when QA selects the SINDONEWS `kalam` rows it listed, then there is at least one, none is settled before it is fetched, and QA lists the saved titles and the saved/rejected counts in the evidence. | QA: first scheduled crawl after the merge (SINDONEWS `kalam` rows listed, fetched, saved/rejected) | yes (QA 11-22: the 11-21 19:00 run listed 200 kalam rows; full_text (crawl_log 7399) logged pre_denied=0 attempted=266 extracted=266; 2 saved, 198 rejected_filter) |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src42_acceptance.py -q`

## Out of scope
- Re-queuing the stored `rejected_filter` `kalam` / `ramadan` rows: that is a production write and needs its own owner decision.
- `religi`; other holiday or religion words; retraining the probe.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| F1 | - | FOLLOW-UP | - | DETIK `ramadan` (food.detik.com/ramadan recipes) listed by the 19:00 run since `ramadan` left the fleet list: 81 rows, all fetched then `rejected_filter` -> SRC-65 (#501) | filed |
| N1 | - | NIT | - | mutant dropping `religi` from OFFTOPIC_CATEGORIES_EXACT survives AC2: equivalent, `religi` is also in the substring list (importance_filter.py:133) | open |
| N2 | - | NIT | - | the 10 sampled kalam titles of the 19:00 listing are religion guides (tafsir, kisah hikmah, dosa/tobat), not haji operations; the probe decides them, which is what AC1 asks | open |

## Dev log (newest first, 1-3 lines per session)
- 2026-11-21 dev: parked patch applied; gold strata refreshed in place (4 rows soft_category -> mixed_bucket, labels unchanged), npz cache re-keyed (X identical), sidecar metrics_test re-measured from the committed weights (recall_general 0.8976 -> 0.9036, all gates pass; EXPERIMENTS.md). Verify 35 passed, tests/unit 4615 passed. AC3 waits on the first scheduled crawl.
- 2026-11-21 owner: option (a) approved. Inside this ticket, refresh the gold strata in place (`filter_gold.jsonl`, labels unchanged) and re-measure the sidecar `metrics_test` and its sha-keyed caches; probe weights stay unchanged and every SYS-37 gate must still pass. Do SRC-42 first; SRC-64 builds on its refreshed gold.
- 2026-11-21 dev: fix built (tickets/SRC-42.fix.patch; Verify 35 passed) but parked: lifting `kalam`/`ramadan` moves 4 frozen gold rows soft_category -> mixed_bucket and the probe sidecar's recall_general 0.8976 -> 0.9036 (all gates pass), so test_label_filter_gold stratum + sidecar drift tests fail; fixing them edits filter_gold.jsonl / the probe artifact (Out of scope: retraining). Owner decides. AC2 tests pass at HEAD (regression guards).

## QA round 1 (2026-11-22 16:xx WIB, HEAD fb5bac5, red 1bdc785) -- PASS
- verify 35 passed; tests/unit 4634 passed, 6 skipped, 2 failed: test_repo_hygiene's two *.md tests raise FileNotFoundError on HANDOFF_2026-09-20.md, one of 11 tracked HANDOFF files deleted (uncommitted) in the owner's working tree; the 11 files at HEAD have no bare CR / control char, so not a regression of any queued diff. tests/integration not required (no DB code).
- red-test diff since 1bdc785: empty.
- Mutants re-run at HEAD (importance_filter.py changed since check 1, SRC-65): scripts/experiments/qa_20261122/qa_mutants.py, output qa_mutants_output.txt: 7/7 killed, N1 survives (equivalent).
- AC3 (run: 1): the first scheduled crawl after c9db945 (11-21 19:00) listed 200 SINDONEWS kalam rows (sitemap_id 476344-476543). Its full_text (12:44-12:48 UTC) logged `pre_denied=0 attempted=266 extracted=266 passed_filter=47 saved=47`; every kalam row's last_crawl_attempt is 12:44:53-12:46:40 UTC (fetched, none settled before fetch). Saved 2 / rejected_filter 198. Saved titles: 476366 "Chairman INC Perkuat Diplomasi Thariqiyah di Chechnya, Jalin Persaudaraan dengan Ketua Persaudaraan Thariqah Naqshbandi" (international); 476446 "KH M Cholil Nafis Dinobatkan sebagai Tokoh Syariah Terbaik 2026" (other_news). The run logged SYS-34's first-save WARNING for kalam.
- Out of scope holds (no re-queue; the 207 old kalam rows untouched; religi untouched; probe weights unchanged).
- PASS.

## QA check 1 (2026-11-21 19:1x-19:4x WIB, HEAD 424b314, red 1bdc785) -- HELD (AC3), round not consumed (rule 12)
- verify 35 passed; tests/unit 4621 passed, 6 skipped, 0 failed. Red-test diff since 1bdc785: empty. test_soft_branch_drop.py lost kalam/ramadan from its soft list in c9db945, as AC1 requires (not an acceptance file).
- Mutants (scratch copy, scripts/experiments/qa_20261121b/qa_mutants_unit_output.txt): 7/7 AC mutants killed, 1 equivalent survivor (N1).
- AC3: the 19:00 run (lock started 12:00:10 UTC, after c9db945) listed 200 SINDONEWS `kalam` rows (sitemap_id 476344-476543, posted 2026-10-09..11-21); at 19:3x all 200 were `pending` with last_crawl_attempt NULL (none settled before fetch). SINDONEWS full_text had not started; QA's wait loop was stopped by the harness for low memory during the crawl, so the saved/rejected counts are read on the next check.
- Diff vs Out of scope: no re-queue, `religi` untouched, probe weights unchanged (importance_probe.npz not in c9db945); the gold/sidecar refresh is the owner's option (a). Holds.
- FOLLOW-UP SRC-65 (#501) filed (F1).

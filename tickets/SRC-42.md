# SRC-42 (#145) -- SINDONEWS `kalam` and JPNN `ramadan` carry haji operations and mudik logistics (news by the rubric) but are denied as religion/holiday verticals at both branch and category level
Status: in-qa
Round: 0 / 3
Red commit: 1bdc785
Contract frozen: 2026-11-21

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given the shipped lists, when they are checked, then `Crawler.is_soft_branch` is `False` for `kalam` and `ramadan`, and neither `category_gate("kalam", "SINDONEWS")` nor `category_gate("ramadan", "JPNN")` is `deny`. | `tests/unit/test_src42_acceptance.py::test_ac1_kalam_and_ramadan_are_not_soft_branches`, `test_ac1_kalam_and_ramadan_are_not_category_denied` | yes |
| AC2 | unit | Given the shipped lists, when they are checked, then `category_gate("ramadan", s)` is `deny` and the source's crawler drops a `ramadan` branch, for `s` in MEDIAINDONESIA and INEWS, and `category_gate("religi", s)` is `deny` for every registered source. | `tests/unit/test_src42_acceptance.py::test_ac2_ramadan_stays_denied_where_it_is_soft`, `test_ac2_religi_is_denied_for_every_source` | yes |
| AC3 | run: 1 | Given the first scheduled crawl after the merge, when QA selects the SINDONEWS `kalam` rows it listed, then there is at least one, none is settled before it is fetched, and QA lists the saved titles and the saved/rejected counts in the evidence. | QA: first scheduled crawl after the merge (SINDONEWS `kalam` rows listed, fetched, saved/rejected) | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src42_acceptance.py -q`

## Out of scope
- Re-queuing the stored `rejected_filter` `kalam` / `ramadan` rows: that is a production write and needs its own owner decision.
- `religi`; other holiday or religion words; retraining the probe.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-11-21 dev: parked patch applied; gold strata refreshed in place (4 rows soft_category -> mixed_bucket, labels unchanged), npz cache re-keyed (X identical), sidecar metrics_test re-measured from the committed weights (recall_general 0.8976 -> 0.9036, all gates pass; EXPERIMENTS.md). Verify 35 passed, tests/unit 4615 passed. AC3 waits on the first scheduled crawl.
- 2026-11-21 owner: option (a) approved. Inside this ticket, refresh the gold strata in place (`filter_gold.jsonl`, labels unchanged) and re-measure the sidecar `metrics_test` and its sha-keyed caches; probe weights stay unchanged and every SYS-37 gate must still pass. Do SRC-42 first; SRC-64 builds on its refreshed gold.
- 2026-11-21 dev: fix built (tickets/SRC-42.fix.patch; Verify 35 passed) but parked: lifting `kalam`/`ramadan` moves 4 frozen gold rows soft_category -> mixed_bucket and the probe sidecar's recall_general 0.8976 -> 0.9036 (all gates pass), so test_label_filter_gold stratum + sidecar drift tests fail; fixing them edits filter_gold.jsonl / the probe artifact (Out of scope: retraining). Owner decides. AC2 tests pass at HEAD (regression guards).

# OPS-58 (#523) -- Judge panel merge task: constructed wrong-merge anchors (different ticker, different QID, surname-only persons) so it can calibrate under OPS-55
Status: in-qa
Round: 0 / 3
Red commit: b25490c
Contract frozen: 2026-11-24

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given entities of one type that share a name token, when wrong-merge anchors are constructed, then a pair is emitted only when (a) both sides hold different tickers, (b) both hold different accepted QIDs (`data/wikidata/keys.jsonl`), or (c) both are multi-word PERSON names sharing no first token, neither contained in the other. Each is labelled `wrong` with `labeller = constructed` and its rule. Pairs sharing a ticker or QID are never emitted. | tests/unit/test_ops58_acceptance.py::test_ac1_only_key_wrong_pairs_are_emitted_labelled_wrong_constructed_with_their_rule, tests/unit/test_ops58_acceptance.py::test_ac1_pairs_sharing_a_ticker_or_qid_are_never_emitted | yes (dev 11-24) |
| AC2 | unit | Given a seed, when the anchors are built twice from the same entities, then the sets are identical, capped at 40 per rule and drawn from entities with >= 20 mentions. | tests/unit/test_ops58_acceptance.py::test_ac2_a_seed_gives_the_same_set_twice_capped_at_40_per_rule_from_entities_with_20_mentions | yes (dev 11-24) |
| AC3 | unit | Given a `merge` calibration over delegate and constructed anchors, when it reports, then it prints agreement, kappa and recall on the combined set (OPS-55's gate), and recall separately on the delegate wrong anchors and on each constructed rule. | tests/unit/test_ops58_acceptance.py::test_ac3_the_report_prints_the_combined_gate_and_recall_per_delegate_and_constructed_rule, tests/unit/test_ops58_acceptance.py::test_ac3_the_report_says_calibrated_or_uncalibrated_by_opsfiftyfive | yes (dev 11-24) |
| AC4 | live: `venv\Scripts\python.exe scripts/judge_panel.py --task merge --calibrate --constructed --seed 20261124` | On production (read-only apart from the `eval:<model>` usage rows), it prints the AC3 numbers and `calibrated` or `uncalibrated`, with >= 30 constructed anchors and a spend of <= $0.20, and exits 0 whatever the values. `data/merge_eval/judging_guide.md` and the prompt are unchanged since 2555c3d. |  | yes (dev 11-24 19:05 WIB: exit 0; 120 constructed (ticker/qid/person 40 each); $0.0193; combined agreement 0.933, kappa 0.866, wrong 129/133 recall 0.970: calibrated; delegate wrong 9/13 0.692, each constructed rule 40/40; guide + prompt unchanged since 2555c3d) |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops58_acceptance.py -q`

## Out of scope
- Running `--prune` on batch 1 or gating batch 2: the next step after the result, and the owner's decision if it stays uncalibrated.
- Changing the judging guide, the prompt, the judges or OPS-55's floors.
- Generic-noun or unit-of-parent negatives (no key makes them true by construction).
- The `rail` and timeline tasks (OPS-57).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-11-24: core/merge_anchors.py (construct_wrong_merges: ticker / qid / person rules, 40 per rule seeded, >= 20 mentions; first-name prefix not a person pair), Anchor.rule, jp.report_calibration, judge_panel.py --constructed --seed (601a25a). Red b25490c (amended before any push: a heredoc had written AC3's regex word boundaries as 0x08). AC4 live calibrated on the combined set, but delegate wrong still 9/13: the constructed rows are easy (EXPERIMENTS 2026-11-24). Verify 6 passed; tests/unit 4716 passed, 2 failed (test_repo_hygiene, pre-existing).

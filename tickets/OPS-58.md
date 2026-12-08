# OPS-58 (#523) -- Judge panel merge task: constructed wrong-merge anchors (different ticker, different QID, surname-only persons) so it can calibrate under OPS-55
Status: closed
Round: 1 / 3
Red commit: b25490c
Contract frozen: 2026-11-24

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given entities of one type that share a name token, when wrong-merge anchors are constructed, then a pair is emitted only when (a) both sides hold different tickers, (b) both hold different accepted QIDs (`data/wikidata/keys.jsonl`), or (c) both are multi-word PERSON names sharing no first token, neither contained in the other. Each is labelled `wrong` with `labeller = constructed` and its rule. Pairs sharing a ticker or QID are never emitted. | tests/unit/test_ops58_acceptance.py::test_ac1_only_key_wrong_pairs_are_emitted_labelled_wrong_constructed_with_their_rule, tests/unit/test_ops58_acceptance.py::test_ac1_pairs_sharing_a_ticker_or_qid_are_never_emitted | yes (dev 11-24; QA r1) |
| AC2 | unit | Given a seed, when the anchors are built twice from the same entities, then the sets are identical, capped at 40 per rule and drawn from entities with >= 20 mentions. | tests/unit/test_ops58_acceptance.py::test_ac2_a_seed_gives_the_same_set_twice_capped_at_40_per_rule_from_entities_with_20_mentions | yes (dev 11-24; QA r1) |
| AC3 | unit | Given a `merge` calibration over delegate and constructed anchors, when it reports, then it prints agreement, kappa and recall on the combined set (OPS-55's gate), and recall separately on the delegate wrong anchors and on each constructed rule. | tests/unit/test_ops58_acceptance.py::test_ac3_the_report_prints_the_combined_gate_and_recall_per_delegate_and_constructed_rule, tests/unit/test_ops58_acceptance.py::test_ac3_the_report_says_calibrated_or_uncalibrated_by_opsfiftyfive | yes (dev 11-24; QA r1) |
| AC4 | live: `venv\Scripts\python.exe scripts/judge_panel.py --task merge --calibrate --constructed --seed 20261124` | On production (read-only apart from the `eval:<model>` usage rows), it prints the AC3 numbers and `calibrated` or `uncalibrated`, with >= 30 constructed anchors and a spend of <= $0.20, and exits 0 whatever the values. `data/merge_eval/judging_guide.md` and the prompt are unchanged since 2555c3d. |  | yes (dev 11-24 19:05 WIB: exit 0; 120 constructed (ticker/qid/person 40 each); $0.0193; combined agreement 0.933, kappa 0.866, wrong 129/133 recall 0.970: calibrated; delegate wrong 9/13 0.692, each constructed rule 40/40; guide + prompt unchanged since 2555c3d; QA r1 21:28 WIB: exit 0 on the resumed run, 120 constructed, $0.0111, same numbers) |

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
| N1 | 1 | NIT | - | mutants 12/17 killed; survivors `ticker rule needs only one side keyed`, `qid rule needs only one side keyed`, `person: single-word names allowed`, `person: any entity type`, `buckets ignore entity type`: the fixture has no ticker-vs-QID-only org, no single-word person with a QID, no QID-keyed org or cross-type QID pair. HEAD is right on each (probe: all four classes emit nothing; control two-QID persons emits `qid`) | open |
| N2 | 1 | NIT | - | first QA run of the AC4 command (21:17 WIB) exited 2: 299 of 300 rows judged, one ticker anchor without an answer, OPS-53's `incomplete ... a rerun resumes` path (pre-existing, documented). The resumed run exited 0 with 300 of 300. A transient provider no-answer, not a value; not reproducible on demand | open |
| N3 | 1 | NIT | - | the cache is keyed on the item's headlines and mention counts, so a rerun is free only on a quiet DB: during the 21:00 extraction both QA runs re-judged (160 / 136 calls, $0.0129 / $0.0111), each far under $0.20 and CALIBRATE_MAX_USD 0.10 | open |
| N4 | 1 | NIT | - | `report_calibration` groups only owner rows when any owner anchor exists, so a future owner-anchored merge task would print no delegate/rule lines; merge has no owner rows today (AC3 names delegate + constructed only) | open |
| N5 | 1 | NIT | - | scripts/judge_panel.py per-row print (labeller + rule column, width 18) also changes the `rail` task's row format; text only, the rail anchors and gate are untouched | open |

## Dev log (newest first, 1-3 lines per session)
- 2026-11-24: core/merge_anchors.py (construct_wrong_merges: ticker / qid / person rules, 40 per rule seeded, >= 20 mentions; first-name prefix not a person pair), Anchor.rule, jp.report_calibration, judge_panel.py --constructed --seed (601a25a). Red b25490c (amended before any push: a heredoc had written AC3's regex word boundaries as 0x08). AC4 live calibrated on the combined set, but delegate wrong still 9/13: the constructed rows are easy (EXPERIMENTS 2026-11-24). Verify 6 passed; tests/unit 4716 passed, 2 failed (test_repo_hygiene, pre-existing).

## QA round 1 (2026-11-24, HEAD 546b121, red b25490c) -- PASS
- verify 6 passed; tests/unit 4716 passed, 6 skipped, 2 failed (test_repo_hygiene, uncommitted HANDOFF_*.md deletions; not this diff); no DB-layer code or migration, no integration run. Red-test diff b25490c..HEAD: empty.
- AC1/AC2/AC3 by their tests plus 17 mutants in a git-archive copy (scripts/experiments/qa_20261124/qa_ops58_r1_mutants.py): 12 killed, the 5 survivors probed on HEAD and right (N1).
- AC4 run live by QA twice: 21:17 exit 2 (one unanswered row, N2), resumed 21:28 exit 0: `constructed anchors: 120 (person 40, qid 40, ticker 40)`; agreement 0.933 on 300, kappa 0.866, wrong 129 of 133, recall 0.970: calibrated [delegate-anchored]; delegate wrong 9 of 13 (0.692), ticker/qid/person 40 of 40 each; spend $0.0111. Path reads only (SELECTs; DB writes only via the usage log). `git diff 2555c3d HEAD -- data/merge_eval/judging_guide.md` empty; `_merge_prompt` has no hunk since 2555c3d.
- Out of scope: no prune, guide, prompt, judge or floor change; rail only in print format (N5).

# Entity pages: the owner's checks, delegated to CTO + PM (2026-11-22, evening)

The owner asked CTO with PM to take the open decisions and do the hand checks. Claude rated the checks; each row's
verdict and note are in the local sheets (not committed: they hold headlines).

| Check | Bar | Result | Decision |
|---|---|---|---|
| SYS-225 AC4: 100 merges (`reports/SYS-225-handcheck/merges.csv`) | ≥ 95 correct | **97/100**. Wrong: #43 Kejaksaan Agung (Jamdatun), a unit; #45 Kejaksaan RI → Kejaksaan and #63 Kepolisian → Polri, generic nouns (Kepolisian includes India's police) | **PASS → apply**, after the backup |
| SYS-225 AC4: Prabowo / Listyo cross-merges (50 articles + plan) | 0 | 0: no group holds both, and no Prabowo mention in the 50 articles changes entity | PASS |
| SYS-226 AC3: 80 `same` answers (`reports/SYS-226-tiebreak/handcheck.csv`) | ≥ 0.95 | **70/80 = 0.875** strict (73/80 = 0.91 lenient). Errors: Kemenkumham's 2024 split read as one ministry ×3, PDI = PDIP, a Danantara subsidiary, "Ministry of Justice", Kepolisian = Polri | **FAIL → no model-judged merge.** PM: the 437 pairs stay unmerged (completeness 0.975 simulated without them); no owner review now; revisit only with batch 2 under a new ticket |
| SYS-228 migration | backup first | Backup `newsaggregator_20261122T110606Z` started 18:06 and was still writing at 18:08 | **Apply** `scripts/migrate.py` once the dump is verified, **before 21:00** |
| SYS-228 AC5: rail labels (`reports/SYS-228-rail/labels.csv`, built 22:44 on the merged entities) | ≤ 50 of 250 hub/noise | **69/250** strict. Stock-list / market-wrap links 22, duplicate entities 13 (BEI is a failed SYS-225 group, SYS-233), co-quoted analysts 10, Reuters attribution 10, BPS table items 7, one syndicated release 5, venue 1, own name 1. List + wire alone: 32 | **FAIL → SYS-133 ships the rail in same-story mode.** Strict, as for SYS-226. The floors are not re-tuned on these anchors; any co-mention retry needs a new ticket with a fresh anchor draw |

## Next steps, in order
1. Confirm the dump is verified (`backup_db.py --check`).
2. Run `scripts/migrate.py`.
3. Run `scripts/merge_entities.py --top 500 --apply`, then AC5 `--completeness`.
4. Run `scripts/build_comentions.py`, then `scripts/comention_anchors.py --report` and label the 250 pairs.
5. Prioritise SYS-232 (#505, wrong ticker on "Meta") before SYS-133 shows KSEI facts.

## Trade-offs accepted
- A delegated rater is not the owner. Claude rated the G2 rows at kappa 0.89 against the owner. The verdicts are strict on generic nouns.
- Any merge is reversible with `--undo-batch`, and there is a pg_dump.

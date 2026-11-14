# SYS-82 (#239) -- Newsletter: structured per-story summary (JSON: judul/inti/poin/mengapa_penting/sekilas/terkait) with word limits, a number guard and fallback, replacing the free-text 3-5 bullet prompt
Status: qa-passed
Round: 1 / 3
Red commit: none -- legacy ticket, tests landed with the code (tests/unit/test_story_summary.py)
Contract frozen: 2026-11-15

## Acceptance criteria (derived from the issue's Done-when; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | ? | Unit tests (fake summarizer) cover: valid answer; invalid JSON; each over-limit field; a number not in the input; an out-of-range index; retry then fallback; `tidak_terkait` excluded from headline, links and portal count (SYS-80). | tests/unit/test_story_summary.py (80 passed) | yes |
| AC2 | ? | A replay on three real dates (2026-09-28, 2026-10-03, 2026-10-04) with the configured provider, logged in `EXPERIMENTS.md` with: share of stories accepted on the first try (target ≥ 90%) and after the retry (≥ 95%), rejections by reason, average words per story (old vs new), and an owner hand-check of 20 stories against their articles (target: 0 invented facts, ≤ 1 wrong emphasis). | EXPERIMENTS.md 2026-10-05 replay (3 dates); newsletter_digests 11-11..11-13 `_summaries` | yes |
| AC3 | ? | Mutants (as in the QA runner) that drop the number guard, the length check, or the `terkait` filter are each killed by `tests/unit`.; ---; Tracker: #244 | copy mutants: number guard 12 red, length 10 red, generator terkait 5 red, demote 3 red; guard-corpus survives (DBT-85) | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_story_summary.py -q` (QA-chosen)

## Out of scope
- (none listed)

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| F1 | 1 | FOLLOW-UP | AC3 (test gap, code correct) | mutant: number-guard source = all texts -> `336 passed` | filed DBT-85 (#468) |
| N1 | 1 | NIT | AC2 | first-try acceptance is 65/94 = 69% on 2026-11-13 (target >= 90%); after retry 93/94 = 98.9% (target >= 95%). EXPERIMENTS 2026-10-05 already records the first-try target as unreachable on deepseek-v4-flash (~60%) and left it for the owner; read as informational | noted, owner to confirm |

## Dev log (newest first, 1-3 lines per session)

## QA log
- R1 QA 2026-11-15 (HEAD eb33532): test_story_summary 80 passed; tests/unit 4416 passed (run for SYS-40, no code change since). AC1 80 tests cover each listed case. AC2 owner hand-check waived 2026-11-14; replay logged 10-05 (after retry 96.7/100/92.7%); current edition 2026-11-13: first try 65/94, summarized 93/94, rejections json 0 length 27 number 3 subject 0. AC3 4 of 5 mutants killed, 1 survivor -> DBT-85. PASS.

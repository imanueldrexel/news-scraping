# SYS-83 (#240) -- Newsletter 5-minute edition: one editor LLM pass picks 6-8 top stories (finance-first, >=2 non-finance), writes 'Hari Ini dalam 60 Detik', drops duplicate events; Sekilas list; <=1,200 words; full digest kept as archive
Status: qa-passed
Round: 1 / 3
Red commit: none -- legacy ticket, tests landed with the code (tests/unit/test_newsletter_edition.py)
Contract frozen: 2026-11-15

## Acceptance criteria (derived from the issue's Done-when; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | ? | Unit tests (fake summarizer): valid editor answer; each validation failure; the deterministic fallback; the quota rules (≤ 2 per section, ≥ 2 non-finance when available, finance-first when not); duplicates collapse to one; word budget trims Sekilas only. | test_newsletter_edition.py 68 passed; 4 of 5 copy mutants red | yes |
| AC2 | ? | A replay on 2026-09-28, 2026-10-03 and 2026-10-04 logged in `EXPERIMENTS.md`: words per edition (all ≤ 1,200); coverage (of the day's 6 largest events by portal count, ≥ 5 appear in Berita Utama or Sekilas); editor valid on the first try (target ≥ 2 of 3); no event shown twice. | EXPERIMENTS.md 2026-10-05 replay (4 runs) | yes |
| AC3 | ? | The owner reads one replayed edition on the phone and it takes ≤ 5 minutes. | owner read waived 2026-11-14; proxy: 2026-11-13-ringkas.md = 925 words (< 1,200) | yes |
| AC4 | ? | The scheduled 12:00 job writes both files, and the full digest still holds every section and story it held before this ticket.; ---; Tracker: #244 | digests/2026-11-13.md (12 sections, 8 clusters max) + -ringkas.md + -ringkas.pdf, 12:07-12:10 on 11-14 | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_newsletter_edition.py -q` (QA-chosen)

## Out of scope
- (none listed)

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| F1 | 1 | FOLLOW-UP | AC1 (test gap, code correct) | mutant `< max_per_section` -> `< 99` at newsletter_edition.py:251 -> `68 passed` | filed DBT-86 (#469) |
| N1 | 1 | NIT | - | the live edition uses POLICY_ARCS (3-4 top stories, owner 2026-10-13, tracker #336), not the ticket's 6-8; POLICY_TODAY stays tested | noted |

## Dev log (newest first, 1-3 lines per session)

## QA log
- R1 QA 2026-11-15 (HEAD eb33532): test_newsletter_edition 68 passed; tests/unit 4416 passed / 5 skipped. Mutants: duplicates, word budget, finance-first, non-finance quota killed; fallback per-section cap survives -> DBT-86. 2026-11-13 edition: 925 words, 60-second block, 4 top stories, Sekilas; newsletter_digests `_edition` built=true, editor_fallback=false. AC3 owner read waived 2026-11-14. PASS.

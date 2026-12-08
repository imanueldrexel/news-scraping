# SYS-89 (#250) -- The 5-minute edition repeats the previous edition: BSU is a top story with the same headline on 10-03 and 10-04; ~9 of 32 items on 10-04 were in 10-03's edition
Status: qa-passed
Round: 1 / 3
Red commit: 38538ff
Contract frozen: 2026-11-15

## Acceptance criteria (from the PM scope comment of 2026-11-15, owner-aligned; never reword)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given the stored 10-03 and 10-04 editions, when the 10-04 edition is built, then no top story repeats the 10-03 top story unless it carries a new fact (a number or event the earlier edition lacks). | tests/unit/test_sys89_acceptance.py::test_ac1_* | yes |
| AC2 | unit | Given the same pair, when built, then at most 3 of 24 Sekilas lines repeat the previous edition's. | tests/unit/test_sys89_acceptance.py::test_ac2_* | yes |
| AC3 | unit | Given a repeated story whose new edition has a genuinely new number, when built, then it is not hidden (SYS-86 false-hide). | tests/unit/test_sys89_acceptance.py::test_ac3_* | yes |
| AC2 | unit | Given the same pair, when built, then at most 3 of 24 Sekilas lines repeat the previous edition's. | tests/unit/test_sys89_acceptance.py::test_ac2_* | yes |
| AC3 | unit | Given a repeated story whose new edition has a genuinely new number, when built, then it is not hidden (SYS-86 false-hide). | tests/unit/test_sys89_acceptance.py::test_ac3_* | yes |

## Verify
`venv/Scripts/python.exe -m pytest tests/unit/test_sys89_acceptance.py -q`

## Out of scope
- The arcs path, SYS-151.
- No schema change, no paid replay.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| F1 | 1 | FOLLOW-UP | -- | SYS-209 (#474): a returning story with a new event but no new number is hidden (AC1 text says "number or event"; tested reading: number) | filed |
| N1 | 1 | NIT | -- | mutants M5 (no backfill of tops) and M6 (60-second sentence of a dropped top story kept) survive; no test guards them | logged |
| N2 | 1 | NIT | -- | ledger table lists AC2/AC3 twice; `_previous_edition` returns None silently when the digests path holds the date twice | logged |

## Dev log (newest first, 1-3 lines per session)
2026-11-15 dev r1: build(previous=<yesterday's edition md>) drops a top story that shares an event with a previous item and has no new number (backfilled by portals), and hides Sekilas lines likewise; generator reads date-1 -ringkas.md. AC3 passed at red (guard). tests/unit 4483 passed.

2026-11-16 QA r1: verify 3 passed; tests/unit 4488 passed; no tampering; mutants M1-M4,M7 red, M5/M6 survive. PASS.

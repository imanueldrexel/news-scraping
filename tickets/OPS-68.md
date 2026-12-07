# OPS-68 (#614) -- verify-web skill: drive the RAG/entitas web UI on its own port with evidence
Status: qa-passed
Round: 1 / 3
Red commit: 6c8c1d1
Contract frozen: 2026-12-08

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | live: `venv\Scripts\python.exe .claude\skills\verify-web\scripts\verify_web.py smoke` | Given Postgres on 5431 and the owner's server on 127.0.0.1:8000, when the smoke runs, then it starts its own uvicorn on a free port other than 8000, its doctor passes, it drives the /entitas search → entity page journey through HTTP the way htmx does, and it exits 0. | smoke exit 0; reports/verify-web/20261208-015621/verdict.json | yes |
| AC2 | live: same command | Given that run, when it ends, then `reports/verify-web/<timestamp>/` holds the request/response transcript and `verdict.json` with every step `ok`, the process it started is gone and its port is free, and the PID listening on 8000 is the one listening before the run. | same run: all steps ok, own pid gone, port free, :8000 pid 47168 before and after | yes |
| AC3 | unit | Given `.claude/skills/verify-web/`, when `tests/unit/test_ops68_acceptance.py` reads it, then SKILL.md has `name: verify-web` frontmatter, and `features/README.md` lists at least 3 feature files that exist, each with the four H2s `Sub-features`, `How to get to it (user POV)`, `Driving it with`, `Gotchas`. | tests/unit/test_ops68_acceptance.py (2 passed) | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops68_acceptance.py -q; if ($?) { venv\Scripts\python.exe .claude\skills\verify-web\scripts\verify_web.py smoke }`

## Out of scope
- A real browser (Playwright is not in the venv); htmx's own JS (`static/page.js`) is not executed.
- Asking a question that spends LLM money: the smoke never calls `/api/answer/*`.
- The crawl pipeline, newsletter and Telegram surfaces (`check_crawlers.py` already drives the crawl).
- Changing any product code under `newscrawler/`.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | -- | The module docstring says `2 = refused`, but every REFUSED path is `sys.exit("REFUSED: ...")`, which exits 1 (`launch --port 8000` -> REFUSED, exit 1). The refusal itself works | noted |
| F1 OPS-70 #619 | 1 | FOLLOW-UP | -- | `ticket.py verify OPS-68` runs the PowerShell Verify line under cmd.exe -> pytest `error: argument -q/--quiet: ignored explicit argument ';'`, exit 4. The same line run in PowerShell exits 0 | filed |

## QA round 1 (2026-12-08 05:17-05:40 WIB, audited c68e1f6, red 6c8c1d1) -- PASS
- Verify, run in PowerShell: 2 passed, then smoke PASS exit 0. Evidence is in `reports/verify-web/20261208-051759/` (01-health.json, 02-entitas-landing.html, 03-entitas-search-fragment.html, 04-entitas-page.html, server.log, transcript.jsonl, verdict.json, all 15 steps `ok`). Its own port was 64850 and :8000 was pid 47168 before and after. `tests/unit`: 5177 passed, 6 skipped. Tampering: `git diff 6c8c1d1..HEAD` on the acceptance test is empty.
- AC1: the smoke launched its own uvicorn on 64850 (pid 2700), the doctor's 5 steps were ok, and it drove /entitas -> the HX-Request fragment (`GET /entitas?q=PT Bumi Flora`) -> /entitas/141380, which has 4 dossier sections. Exit 0. Pass.
- AC2: same run. Its pid was gone and its port free; `.instance.json` was removed; the :8000 pid was unchanged. Pass. Extra check: `launch --port 8000` was REFUSED, with no state file written.
- AC3: 2 passed. Pass.
- Mutants (`scripts/experiments/qa_2026-12-08/ops68_mutants.py`, scratch copies with REPO pinned): M1 cleanup never kills, M2 fragment without HX-Request, M3 wrong entity href. All 3 were killed (exit 1, with a named `[FAIL]` step).
- Out of scope: the diff touches only `.claude/skills/verify-web/`, `.gitignore` and the ledger. No `newscrawler/` code changed, and `/api/answer` is never called ("no LLM spend": before=after=(0, 0.0)).

## Dev log (newest first, 1-3 lines per session)
- 2026-12-08: committed red 6c8c1d1 and the skill; handed to QA (status: ready-for-qa).
- 2026-12-08: built .claude/skills/verify-web (SKILL.md, scripts/verify_web.py, features/ x4). Verify green: 2 unit passed; smoke PASS, evidence reports/verify-web/20261208-015621/verdict.json, :8000 pid 47168 unchanged. Uncommitted: awaiting the owner's go to commit (red tests first).

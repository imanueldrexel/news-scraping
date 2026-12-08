# OPS-71 (#620) -- Agent rules live in tests and hooks, not CLAUDE.md prose: convert the enforceable claims, cut CLAUDE.md to what no check catches
Status: qa-passed (round 2, 2026-12-08)
Round: 2 / 3
Red commit: ece51fb
Contract frozen: 2026-12-08

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a fixture tree with one planted violation each, when the repo lints run, then each one names its violation: a script that imports `newscrawler` before `load_dotenv()`; a `WebsiteName` member missing from `URL`, `CRAWLER_DICT` or `WEB_URL_DICT`; a new `domain`/`core` -> `infrastructure`/`application` import beyond the frozen list; a `create_all(` call; a `FAISS.load_local` call site beyond the frozen list. On HEAD's tree every lint passes. | tests/unit/test_ops71_acceptance.py::test_ac1_* (11) + tests/unit/test_ops71_core_layer.py (4) | yes (r2: B1 verified) |
| AC2 | unit | Given a test session whose repo root lies under `.claude/worktrees`, or whose interpreter is not the repo's `venv`, when the session-start guard runs, then it refuses with a reason that names the rule. | tests/unit/test_ops71_acceptance.py::test_ac2_* (4) | yes |
| AC3 | unit | Given a commit message whose subject type is `fix\|feat\|test\|qa\|exp\|docs` and that has no `Refs #N` footer, when `ticket.py check-commit-msg` runs, then it exits 1. A `state(...)` or `chore(...)` message passes, and so does every such commit since 2026-11-14. | tests/unit/test_ops71_acceptance.py::test_ac3_* (10) | yes |
| AC4 | unit | Given an issue body, when `ticket.py lint-body` runs, then it exits 1, naming each failure, when the body has fewer than 2 or more than 5 AC lines, an AC without a kind, no single-command `## Verify`, no `## Out of scope` list, or more than 40 lines; both filled templates pass. And `ticket.py next-id OPS` prints `OPS-<max+1>` from the titles gh returns. | tests/unit/test_ops71_acceptance.py::test_ac4_* (11) | yes |
| AC5 | unit | Given CLAUDE.md, when the test reads it, then it is under 10,000 bytes, lists no `migrate_*.sql` file (MIGRATIONS in `scripts/migrate.py` is the one list), and every repo path it names in backticks exists. | tests/unit/test_ops71_acceptance.py::test_ac5_* (4) | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops71_acceptance.py -q`

## Out of scope
- A GitHub Actions workflow (none exists; `tests/unit` + `.githooks` are the gate).
- Fixing the 4 existing layer violations (frozen, not fixed).
- Which remaining text is kept: OPS-72 decides that by ablation.
- Deleting the abandoned microservices prototype.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| B1 | 1 | BLOCKER #626 | AC1 | `pytest tests/qa/qa_1208/test_qa_ops71_core_layer.py` -> 2 failed, 1 passed: a planted `newscrawler/core/leak.py` (infrastructure) or `core/leak2.py` (application) gives `check_all(...) == []`; control (same import under `domain/`) is named. `repo_rules.py:124-134` walks `newscrawler/domain` only; HEAD `core` already has 5 such files, none frozen | verified (r2, bc16c18: repro 3 passed; QA mutants domain-only walk / registry exemption for every core file / registry may import anything: 3/3 killed) |
| N1 | 1 | NIT | - | `session_refusal` accepts any interpreter whose prefix dir is named `venv` (`C:/other/venv` -> None); stricter would also refuse QA's git-archive scratch copies, which run on the main venv | logged |
| N2 | 1 | NIT | - | AC1 HEAD test prints 6 DeprecationWarnings (invalid escape `\S`, `\w`) from `ast.parse` of HEAD files | logged |
| N3 | 1 | NIT | Out of scope | 5 layer imports frozen where the issue says 4 (3 infrastructure + 2 application); the count is HEAD's, nothing was fixed | logged |
| N4 | 2 | NIT | - | `core/crawler_dict_list.py` may import any `...datasource.scrapers.*` module (a prefix, not an exact frozen pair); needed so a new source passes the registry lint, but a new scraper import there is never named | logged |
| N5 | 2 | NIT | - | `test_ac3_every_ticket_commit_since_ops50_passes` needs a `.git`, so it fails in a git-archive scratch copy (QA mutants deselect it); it passes in the repo | logged |

## Dev log (newest first, 1-3 lines per session)
- 2026-12-08 (B1 #626): `layer_violations` walks `newscrawler/core` too ("layer: core imports ..."); HEAD's 4 core imports frozen (event_judge, knowledge_extractor, moment_label, timeline_monitor). `core/crawler_dict_list.py` may import `...datasource.scrapers.*` only (the scraper registry, or every new source would fail the lint). QA repro 3 passed; regressions in `tests/unit/test_ops71_core_layer.py`; mutants 4/4 killed; tests/unit 5262 passed, 6 skipped.
- 2026-12-08: `newscrawler/tools/repo_rules.py` (dotenv order, registry, layer ratchet, create_all, load_local; frozen: DBT-91, DBT-92, 5 layer imports = 3 infrastructure + 2 application, the issue said 4), `tests/conftest.py` session guard, `ticket.py` Refs rule + `lint-body` + `next-id`, CLAUDE.md 38,398 -> 3,778 B, write-ticket uses lint-body/next-id. SYS-221/259/293 tests no longer read CLAUDE.md (notes in their ledgers).

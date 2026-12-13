# OPS-78 (#641) -- A full C: drive is invisible: no free-space alarm on the 05:30 line, and backup_qdrant.py fills the disk further and orphans snapshots inside the Docker VHDX
Status: qa-passed
Round: 1 / 3
Red commit: 8ae61df
Fix commit: 44d424d, 703237e (Interrogate fixes)
Contract frozen: 2026-12-13

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given the drive holding the repo has less free space than `HOST_MIN_FREE_GB` (default 20), when the 05:30 health check runs, then it sends one message, separate from the ADR-040 dense message, naming the drive, its free GB and the limit. At or above the limit it sends no disk message. A failing free-space read is logged as a warning, never raised. The existing health-check tests pass unchanged on a machine with any amount of free space. | tests/unit/test_ops78_acceptance.py::test_ac1_* (alarm, separate from dense, boundary, env fallback, failing read, conftest stub) | yes |
| AC2 | unit | Given free space below `HOST_MIN_FREE_GB`, or below 1.5x the size of the newest snapshot set in `backups/qdrant/`, when `backup_qdrant.py` runs, then it exits 1 before any POST to Qdrant, prints the free GB and the needed GB to stderr, and deletes no existing snapshot. | tests/unit/test_ops78_acceptance.py::test_ac2_* (floor, 1.5x newest set, this run's collections, empty dir, zero HTTP calls) | yes |
| AC3 | unit | Given a snapshot whose download fails (an HTTP error, an empty file, or an `OSError` with errno ENOSPC from the write), when `backup_qdrant.py` runs, then: `main` exits 1 with a one-line stderr message naming the error, with no traceback; no `.partial` file remains and nothing is pruned; a DELETE is sent for the snapshot it created. | tests/unit/test_ops78_acceptance.py::test_ac3_* (HTTP error, mid-stream reset, empty file, ENOSPC, failing DELETE, second collection) | yes |
| AC4 | unit | Given Qdrant holds snapshots left in a collection by an earlier run, when `backup_qdrant.py` runs, then for each collection it backs up it calls `GET /collections/{c}/snapshots` and deletes every snapshot listed. It does this before creating a new snapshot and again on the way out, on success or failure. A failing list or delete is printed and does not change the exit code by itself. | tests/unit/test_ops78_acceptance.py::test_ac4_* (before and after, after failure, failing or malformed list/delete) | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops78_acceptance.py tests/unit/test_ops77_acceptance.py tests/unit/test_ops67_acceptance.py tests/unit/test_run_scheduled_health_check.py -q`

## Out of scope
- OPS-77 AC3's four dense causes and its `dense=ok` line: the disk alarm is its own message, so "with all four clean, dense=ok" is unchanged.
- Qdrant `KEEP = 7`: ADR-040 and OPS-77 AC5 freeze "newest 7", so changing it needs an owner ADR amendment after AC5 closes. Also snapshot compression and float16 originals.
- Compacting the VHDX or making it sparse (ops, OPERATIONS.md); deleting existing snapshots or backups by hand.
- Free space inside the WSL2 ext4 disk; the crawl's own alerts (OPS-79); repair backups (OPS-80).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | AC3 | With the per-download DELETE moved back after the `try`, every test stays green (the way-out sweep covers it). No test fails the list and the download together, where that DELETE is the only cleanup: HEAD sends it, the mutant leaves the new snapshot in the container. | noted |
| N2 | 1 | NIT | -- | One byte under the limit reads "20.00 GB free, under the limit of 20 GB" (and "only 20.00 GB free; need 20.00 GB"): the display rounds. | noted |
| N3 | 1 | NIT | -- | `decimal` is imported inside `disk_space.limit_bytes` so the frozen test's list of module-level imports still passes. | noted |
| N4 | 1 | NIT | -- | A bare `backup_qdrant.py` takes no lock, so its sweep can delete another run's in-container snapshot (already in the Dev log and OPERATIONS.md). | noted |

## QA round 1 (2026-12-13, audited 54507ed) -- PASS
- Tamper: `git diff 8ae61df..HEAD -- tests/unit/test_ops78_acceptance.py` empty; the seven protected files since 675f18e empty. `.env.example`, `KEEP = 7` and the dense message are unchanged (Out of scope held).
- `ticket.py verify OPS-78`: 119 passed, exit 0. The ten targeted files: 245 passed (249 run, the extra 4 are `test_ops71_core_layer.py`). `repo_rules`: exit 0, empty. `pytest tests/unit`: 5664 passed, 6 skipped. No DB code or migration changed, so no integration run.
- Low-disk proof (scratch `git archive`, `shutil.disk_usage` free=0): with `_plenty_of_disk` the six suites that touch the health check are green; without it 36 tests fail (health check 24, ops77 10, ops67 1, crawl-log orphans 1).
- Mutants: 33 run, 31 red. Survivors: the DELETE one (N1), and dropping only the `OSError` wrap in `_download_one`, which `main`'s own `OSError` catch makes equivalent for AC3 (dropping both is red).
- Real script and real `requests` against a stub server on a random port: refusal makes 0 requests; success sweeps, sends `Accept-Encoding: identity`, keeps 7 per collection; short body, HTTP 500 and failing list behave per AC3/AC4. `_low_disk_message` on the real C: drive names it, its free GB and the limit.
- Not re-run by QA: the identity header against a real Qdrant (the dev's `:6399` container check).
- No prod database, `:6333` or `:8000` contact; no `.env`; no LLM calls; scratch copies removed.

## Dev log (newest first, 1-3 lines per session)
- 2026-12-13 dev: Claude + Antigravity Interrogate of 44d424d; six verified findings fixed in 703237e, F3 ruled unchanged; 44 regressions in `tests/unit/test_ops78_regressions.py`. Handed to QA.

### Interrogate on 44d424d and what 703237e changed
1. Claude F1 (HIGH, hole older than OPS-78): a short download was renamed into place as a good snapshot (installed `urllib3` 1.26.15 does not enforce lengths). A download that does not match a positive `Content-Length` now raises `truncated snapshot` before the rename.
   - Beyond the finding as written: the download sends `Accept-Encoding: identity`. A throwaway `qdrant/qdrant:v1.20.3` on `:6399` gzips the snapshot for requests' default header (chunked, no `Content-Length`), so the check alone would never have fired. With `identity` the length is present and equals the file size; `snapshot()` ran end to end against that container.
2. Claude F2 + Antigravity F2 (LOW): one malformed list entry dropped the whole sweep. Each entry is now checked on its own; a bad one is warned about and skipped.
3. Antigravity F1 + F4 (LOW): `-0.0` reads as `0`; `disk_space.limit_bytes` (Decimal) gives the floor to both callers and 1.5x is `(3 * newest + 1) // 2`. At `HOST_MIN_FREE_GB=1.07` or `0.067`, free space equal to the limit used to fail. `decimal` is imported inside the function: the frozen static test lists the module-level imports of `disk_space.py`.
4. Claude F4 (LOW): list and delete use `CONTROL_TIMEOUT_S = 30`; create, download and restore keep 600.
5. Antigravity F3 (LOW): a 200 POST without a non-empty string `result.name` is a one-line exit 1, no traceback.
6. Antigravity unlink note (LOW): a failed `.partial` unlink is a warning on stdout and keeps the download error on stderr.
- F3, ruling: AC2-before-AC4 precedence retained. Frozen AC2 wants a refused run to make no call that changes Qdrant (its test asserts no call at all), so a low-disk run does not sweep in-container leftovers.

### Verification at 703237e
- `git diff 8ae61df..HEAD -- tests/unit/test_ops78_acceptance.py` and `git diff 675f18e..HEAD -- .env.example scripts/run_scheduled_index_upkeep.py`: empty.
- `scripts/ticket.py verify OPS-78`: `119 passed`.
- The ten files (ops78 acceptance + regressions, ops77, ops67, health check, crawl-log orphans, ops65, vector-writer guard, ops71, ops74): `245 passed`.
- Regressions: `31 failed, 14 passed` on 44d424d's code, `44 passed` at 703237e (one of the 45 was dropped as a wrong test expectation). 12 mutants of the fixes in a scratch copy: 12/12 red.
- `python -m newscrawler.tools.repo_rules`: exit 0, no output.
- `pytest tests/unit -q`: `5664 passed, 6 skipped` (618 s).
- No prod database, Qdrant or `:8000` touched; nothing pushed.
- 2026-12-13 dev (dev from 675f18e; Shape A). Red 8ae61df: 43 cases, `43 failed` on the base tree (40 at "disk_space.py is not built", 3 static/doc). With only a seam-only `disk_space.py` stub: `40 failed, 3 passed`, the 3 being behaviour the base already has. Fix 44d424d.
  - The red commit was amended once before the fix commit (eee2dd0 -> 8ae61df): one static assertion used `sys.stdlib_module_names`, which Python 3.9 lacks. `43 failed` on base was re-proved with the amended file; `git diff 8ae61df..HEAD -- tests/unit/test_ops78_acceptance.py` is empty.

### Design calls
- GB = 1e9 bytes (decimal, as the issue's snapshot sizes and `store_repair.py`). Both checks compare bytes, strictly `<`; equal passes.
- AC2 comes before AC4: a refused run makes no GET, DELETE or POST. AC4's "on the way out" starts once the preflight has passed.
- "Newest snapshot set" = each of this run's collections' newest file, summed (one run's files do not share a stamp).
- A free-space read that fails: the health check warns and carries on (AC1); `backup_qdrant.py` refuses with exit 1, since it cannot know the set fits.
- DELETE is best-effort on every path, success included. Before, a failed DELETE after a good download exited 1 and skipped the prune.
- stderr holds the one fatal line; cleanup failures and a bad `HOST_MIN_FREE_GB` print to stdout.
- `except OSError` around the download also catches requests' mid-stream errors (`RequestException` is an `IOError`), which used to escape as a traceback.
- `--drill` goes through `snapshot()`, so it gets the preflight and cleanup too; `--check` and `--restore` are unchanged.
- OPS-67 mutant anchors: `_download_then_prune` keeps the `written`/prune lines byte-identical. The 6 `backup_qdrant.py` mutants of `scripts/experiments/qa_2026-12-07/mutants_sys291_ops67.py`, replayed in a scratch copy: 5/6 killed. "restore missing file ok" now survives because `main` catches `OSError`, so the restore exits 1 without the guard too (checked: with the old `except` it is red again). Only the message differs.
- Concurrency (not fixed): a bare `backup_qdrant.py` takes no lock, and the sweep deletes any in-container snapshot of its collections, including one a second run is downloading.
- Landing: `backup_qdrant.py` runs in the 01:30 upkeep job that OPS-77 AC5 is watching (held to 12-15), so when this reaches the live checkout is the owner's call.

### Verification at 44d424d
- `git diff 8ae61df..HEAD -- tests/unit/test_ops78_acceptance.py`: empty.
- Verify (and `scripts/ticket.py verify OPS-78`): `119 passed`; the OPS-78 file alone: `43 passed`.
- test_crawl_log_orphans, test_ops65, test_vector_writer_guard, test_ops71, test_ops74: `82 passed`.
- `python -m newscrawler.tools.repo_rules`: exit 0, no output.
- `pytest tests/unit -q`: `5620 passed, 6 skipped` (576 s), run with this ledger in the tree
- No prod database, Qdrant or `:8000` touched; no `.env` copied; nothing pushed.

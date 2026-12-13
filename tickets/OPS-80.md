# OPS-80 (#643) -- Repair backups and container logs grow without bound
Status: passed
Round: 1 / 3
Red commit: a9e0f04
Fix commit: 44feedb, da6a702 (Interrogate F1-F5)
Contract frozen: 2026-12-13

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given `backups/` with repair dirs older and newer than `--keep-days` (default 14; a dir's age is its newest file), plus `pg_dump/` and `qdrant/`, when `scripts/prune_repair_backups.py` runs, then: it lists each old dir with its size and deletes nothing; with `--apply` it deletes exactly those dirs; it never touches `pg_dump/`, `qdrant/` or a top-level file. | tests/unit/test_ops80_acceptance.py::test_ac1_* (dry run, --apply, protected names in any case, top-level files, newest file, 14 d boundary, --keep-days, junctions, read-only and locked files, missing dir, re-check before delete, static guards) | yes |
| AC2 | unit | Given `docker/docker-compose.yaml`, when it is parsed, then `postgres` and `qdrant` each have `logging: {driver: json-file, options: {max-size: 10m, max-file: "3"}}`, and `test_ops67_acceptance.py::test_ac1_*` still passes. | tests/unit/test_ops80_acceptance.py::test_ac2_*; tests/unit/test_ops67_acceptance.py::test_ac1_* | yes |
| AC3 | owner | The owner decides three things: whether to run `prune_repair_backups.py --apply` on the existing 35.41 GiB, whether to schedule it, and when to recreate the two containers so the log limits take effect. | | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops80_acceptance.py tests/unit/test_ops67_acceptance.py -q`

## Out of scope
- FAISS repair-copy free-space guards (`store_repair.py`, `rechunk_stale_chunks.py`, `repair_store_consistency.py`, `requeue_cascaded_articles.py`): trimmed per owner decision 2026-12-13 because SYS-304 (#638) retires FAISS writes and repair copies.
- Retiring FAISS and its repair copies (ADR-040 Phase 2c/2d, SYS-304/SYS-305); the Postgres row dumps (`rows.json`, `*.jsonl`) inside each backup.
- pg_dump and Qdrant snapshot retention (OPS-23; OPS-77/ADR-040); pruning Docker images and volumes; compacting the VHDX.
- Recreating the containers or running `--apply` within this ticket; host free-space alarms (OPS-78).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | - | Mutant `os.lstat(entry.path)` -> `entry.stat(follow_symlinks=False)` in `scan()` survives the tests, and the two differ on NTFS (hard link written via its other name: entry 30.0 d / 1 byte, lstat 0.0 d / 101 bytes). HEAD uses `os.lstat`, so no defect | noted |
| N2 | 1 | NIT | - | 3 mutants survive with no practical effect: re-check `<=` -> `<` (needs a file written after the listing with an mtime of exactly 14 d), nested link size counted (junction `st_size` is 0), `scan()` walking a swapped-in link (`prune` then skips it anyway) | noted |
| N3 | 1 | NIT | - | A dir under `backups/` named other than `pg_dump`/`qdrant` is a candidate, so a `DB_BACKUP_DIR` set to another one would be too. Unset in the main `.env` today (0 lines); AC1 names the two protected dirs | noted |

### QA round 1 (2026-12-13, audited 7c62831): HELD (AC3)
No BLOCKER, no FOLLOW-UP. The round is not consumed (rule 12).
- AC1 PASS. Verify `32 passed`; 38 script mutants, 34 killed, 4 survivors (N1, N2). CLI run of the HEAD script on a scratch fixture: dry run changed nothing; `--a`, `--app`, `--backup-dir ""`, `--keep-days 0`/`-5` exit 2; `--apply` deleted only the listed unlocked dir, the locked one exited 1; `PG_DUMP/`, `Qdrant/`, top-level file and junction targets survived.
- AC2 PASS. `test_ac2_*` and `test_ops67_acceptance.py::test_ac1_*` pass; 6 compose mutants, 6 killed; `docker compose ... config` exit 0 and renders `json-file` / `10m` / `"3"` on `postgres` and `qdrant`. The live containers still have `LogConfig.Config={}` (not recreated, AC3).
- AC3 [owner] not checkable: no decision on #643, in EXPERIMENTS.md or in git.
- Dry run on the main checkout's `backups/` (no `--apply`, 16:21 WIB): 12 dirs, 25.05 GiB, `26894442833` bytes, kept `sys91_ALL_20261130T153743Z` (11120121768 bytes, passes 14 d 2026-12-14 22:38 WIB). An independent walk gave the same figures; its hash of all 234 entries (path, size, mtime) was identical before and after.
- Guards (`test_run_lock` first): `125 passed`. Full `tests/unit`: `5706 passed, 6 skipped` (709 s). No DB code or migration changed, so no integration run.
- Tampering: acceptance-test diff from a9e0f04 empty; the four trimmed FAISS files unchanged from `dev`. Out of scope respected (diff is 6 files). `OPERATIONS.md` doc-path violations: 16 on `dev`, 16 on HEAD, none new; `repo_rules.check_all`: 0.

### QA round 1, AC3 cleared (2026-12-13, audited 7c62831): PASS
The HELD evidence above is committed at c98c31f. `git diff 7c62831..c98c31f` outside this ledger is empty, so AC1 and AC2 stand; the full suite and the mutants were not re-run.

Owner's AC3 decisions, 2026-12-13 (Orca item 23, event e427, relayed in the QA follow-up task), verbatim:
1. **Run `prune_repair_backups.py --apply`:** Yes — run `--apply` now on the existing 12 dirs / 25.05 GiB (keeping `sys91_ALL_20261130T153743Z` / 10.36 GiB until 2026-12-14 22:38 WIB). This will be executed during post-QA `dev` landing (explicitly out of scope of `#643` QA).
2. **Schedule `prune_repair_backups.py`:** One-off only — do NOT create a Task Scheduler job (`SYS-304` retires FAISS repair copies next; avoids repair overlap).
3. **Recreate `newsaggregator-postgres` and `newsaggregator-qdrant`:** Yes — recreate both right after landing `OPS-80` to `dev` (outside crawl windows, verified via `docker inspect`). This will be executed during post-QA `dev` landing (explicitly out of scope of `#643` QA).

The owner also approved landing OPS-80 to `dev` and closing #643 once QA posts PASS. #643 stays open until that landing.

- AC3 PASS: all three decisions are recorded. QA ran no `--apply`, created no scheduled task and recreated no container.
- Re-run at c98c31f: `ticket.py verify OPS-80` `32 passed`, exit 0; `docker compose -f docker/docker-compose.yaml config --quiet` exit 0; acceptance-test diff from a9e0f04 and the four trimmed FAISS files against `dev` empty.

VERDICT: PASS

## Dev log (newest first, 1-3 lines per session)
- 2026-12-13 dev (Interrogate rulings). Two cross-vendor passes on 59941d0 (Antigravity ctx_07bf43432691, Claude ctx_caafce3ca8b8) converged on F1-F5 and the AC3/docs nuances. Fixed in da6a702. Ready for QA; not pushed.
- 2026-12-13 dev (dev from 7d39ab1; Shape A). Red a9e0f04: 29 cases on the base tree, 4 failed and 25 errored at "prune_repair_backups.py is not built", 0 passed. Fix 44feedb. Not pushed, #643 labels untouched; next is the cross-vendor Interrogate.

### Design calls (Shape A)
- Candidates: every top-level real dir of the backup dir except `pg_dump` and `qdrant` (casefolded). No tag regex, so a new repair's naming is covered. Top-level files, symlinks and junctions are never candidates.
- Age is the newest file or link, strictly older than `--keep-days`; with none at all, the dir's own mtime. Manual `os.scandir` walk with `os.lstat`: Python 3.9's `os.walk` descends into junctions and `islink()` misses them.
- `--apply` scans each dir again right before `rmtree` (a fresh file or a swapped-in link skips it), clears read-only bits, and carries on past a failure, then exits 1.
- A `scan()` error during the listing is not caught: traceback, exit 1, nothing deleted.
- Stdlib only, no `.env`, no env knob. No edit to `store_repair.py`, `rechunk_stale_chunks.py`, `repair_store_consistency.py` or `requeue_cascaded_articles.py`.

### Interrogate rulings (both passes; fixed in da6a702, proof in tests/unit/test_ops80_regressions.py)
| # | Sev | Finding at 59941d0 | Fix | Tests |
|---|-----|--------------------|-----|-------|
| F1 | high | `--backup-dir ""` was `Path(".")`: the current directory; `--a` abbreviated `--apply` | an empty or blank value is refused (exit 2); `allow_abbrev=False` | `test_f1_*` |
| F2 | med | an old junction swapped in after the listing: `_chmod_retry` swallowed rmtree's `os.path.islink` refusal, so it printed `deleted` and exited 0 | `--apply` checks for a link again and skips it; `_chmod_retry` retries only unlink/remove/rmdir and re-raises the rest | `test_f2_*` |
| F3 | med | a dir name cp1252 cannot encode raised mid-run, after earlier deletes | stdout and stderr use `errors="backslashreplace"` | `test_f3_*` |
| F4 | low | a huge `--keep-days` overflowed float | compare `now - newest` with `keep_days * DAY`, in the listing and the re-check | `test_f4_*` |
| F5 | low | a pre-1970 mtime crashed `time.localtime()` on Windows | the line shows `epoch <seconds>` | `test_f5_*` |

13 cases. Against the 59941d0 script in a scratch copy: `13 failed`. At da6a702: all 13 pass.

### AC3 owner checklist
1. Run `--apply` on the existing backups? Today it deletes 12 dirs, 25.05 GiB (dry run below). The 13th, 10.36 GiB, passes 14 days about 2026-12-14 22:38 WIB.
2. Schedule it? Not while a store repair is in progress. A newly made `faiss_<stamp>/` can already read as old (first note below), so check it before `--apply`.
3. When to recreate the containers? Once this is merged, the next `docker compose up -d` recreates `postgres` and `qdrant`, which turns log rotation on. So the merge and that command set the time.

### Observed while building (AC1 age rule kept as frozen)
- `copytree` keeps the source's mtimes. A `faiss_<stamp>` dir (`repair_store_consistency.py`, no rows file) holds only copies, so one made today from an index untouched for 14+ days reads as old at once. This follows AC1's "newest file" rule. It matters for AC3 if the prune is scheduled. In OPERATIONS.md.
- `--backup-dir ""` resolved to the current directory (F1, fixed). A dir that is named explicitly, `.` included, is still treated as a backup dir. The default is unaffected.

### AC3 evidence: dry run on the main checkout's backups/ (2026-12-13, read-only, no --apply)
`venv\Scripts\python.exe scripts/prune_repair_backups.py --backup-dir "C:\Users\bdrex\Documents\Personal\news-scraping 2\backups"`, exit 0:
```
DRY RUN (--apply deletes): 12 dir(s), 25.05 GiB older than 14 days in C:\Users\bdrex\Documents\Personal\news-scraping 2\backups
faiss_20260925T152502Z  0.50 GiB (539747564 bytes)  newest 2026-09-25 22:25  78.7 d
faiss_20260925T182149Z  0.51 GiB (547559506 bytes)  newest 2026-09-26 01:19  78.6 d
faiss_20260925T182305Z  0.49 GiB (524438730 bytes)  newest 2026-09-26 01:23  78.6 d
faiss_20260926T043511Z  0.74 GiB (790202624 bytes)  newest 2026-09-26 11:35  78.2 d
src54_20260926T075610Z  0.74 GiB (792299037 bytes)  newest 2026-09-26 14:56  78.0 d
src60_KUMPARAN_20261008T101051Z  2.39 GiB (2564742667 bytes)  newest 2026-10-08 17:10  65.9 d
sys105_ALL_20261008T101935Z  2.39 GiB (2570126798 bytes)  newest 2026-10-08 17:19  65.9 d
sys109_ALL_20261008T130410Z  2.25 GiB (2413387656 bytes)  newest 2026-10-08 20:04  65.8 d
sys109_VIVA_20261012T051711Z  3.40 GiB (3653959125 bytes)  newest 2026-10-12 12:17  62.1 d
sys137_VIVA_20261012T051637Z  3.43 GiB (3682666537 bytes)  newest 2026-10-12 12:16  62.1 d
sys137_VIVA_20261012T052324Z  4.05 GiB (4344184242 bytes)  newest 2026-10-12 12:23  62.1 d
sys91_ALL_20261012T182959Z  4.16 GiB (4471128347 bytes)  newest 2026-10-13 01:30  61.6 d
total: 12 dir(s), 25.05 GiB (26894442833 bytes); kept 1 dir(s)
```
The one kept is `sys91_ALL_20261130T153743Z` (10.36 GiB), which passes 14 days about 2026-12-14 22:38 WIB.

### Verification at da6a702
- `git diff a9e0f04..HEAD -- tests/unit/test_ops80_acceptance.py`: empty. `git diff dev..HEAD --` the four protected files: empty.
- `scripts/ticket.py verify OPS-80`: `32 passed, 1 warning`, exit 0.
- test_run_lock, ops80 acceptance + regressions, ops67, ops71, dbt92, vector_writer_guard: `125 passed, 9 warnings`.
- `docker compose -f docker/docker-compose.yaml config --quiet`: exit 0. No `up`, no container touched.
- Dry run on the main checkout's backups/ (no `--apply`): exit 0, the same 12 dirs and `26894442833 bytes` as below, `kept 1 dir(s)`.
- `pytest -p no:cacheprovider tests/unit`: `5706 passed, 6 skipped, 27 warnings` (645 s).
- No prod Postgres, Qdrant or `:8000` contact; no `.env`; nothing pushed.

### Verification at 44feedb
- `git diff a9e0f04..HEAD -- tests/unit/test_ops80_acceptance.py`: empty. `git diff dev..HEAD --` the four protected files: empty.
- `scripts/ticket.py verify OPS-80`: `32 passed`, exit 0 (run with this ledger freshly `init`ed, the Verify command needing it).
- test_run_lock, ops80, ops67, ops71, dbt92, vector_writer_guard: `112 passed`.
- `docker compose -f docker/docker-compose.yaml config --quiet`: exit 0. No `up`, no container touched.
- `pytest -p no:cacheprovider tests/unit`: `5693 passed, 6 skipped` (615 s).
- `git status --short`: empty. No prod Postgres, Qdrant or `:8000` contact; no `.env`; nothing pushed.

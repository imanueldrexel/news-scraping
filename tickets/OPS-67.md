# OPS-67 (#604) -- ADR-040 P1-a: Qdrant container, .wslconfig memory headroom, out-of-WSL2 snapshots, and restore drill
Status: qa-passed
Round: 1 / 3
Red commit: 2e8f87c
Contract frozen: 2026-12-07

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given `docker/docker-compose.yaml`, when parsed, then it defines a `qdrant` service (`container_name: newsaggregator-qdrant`) pinned to an explicit `qdrant/qdrant:<tag>` image with `restart: unless-stopped`, `127.0.0.1`-bound port(s), a healthcheck, and a named volume `newsaggregator_qdrant` (never a Windows host bind mount). | tests/unit/test_ops67_acceptance.py::test_ac1_compose_defines_pinned_local_qdrant_on_a_named_volume | yes |
| AC2 | unit | Given `scripts/backup_qdrant.py` with a mocked Qdrant HTTP API, when run for a collection list, then it writes snapshots atomically (`.partial` -> `.snapshot`) under `backups/qdrant/` (outside WSL2), retains the newest `7` per collection only after a verified non-empty snapshot exists, exits non-zero without pruning on HTTP/empty-file failure, and `--check` exits 0 when fresh and 1 when missing or older than `QDRANT_BACKUP_MAX_AGE_HOURS` (default 48). | tests/unit/test_ops67_acceptance.py::test_ac2_snapshot_atomic_out_of_wsl_retention_and_check | yes |
| AC3 | unit | Given `scripts/backup_qdrant.py --restore` with a mocked Qdrant HTTP API, when given a snapshot file under `backups/qdrant/`, then it uploads and recovers the collection and exits non-zero on missing file or HTTP failure. | tests/unit/test_ops67_acceptance.py::test_ac3_restore_uploads_and_recovers_and_fails_loudly | yes |
| AC4 | live: `venv\Scripts\python.exe scripts/backup_qdrant.py --drill` | Given `newsaggregator-qdrant` running from `docker/docker-compose.yaml` and a `.wslconfig` memory cap leaving room for Qdrant + Postgres, when the restore drill runs on a throwaway collection (seed points -> snapshot copied to `backups/qdrant/` -> drop collection -> restore from the Windows file -> verify point count and payloads -> delete throwaway collection), then it prints `RESTORE DRILL: PASS`, elapsed seconds, named-volume verification (`newsaggregator_qdrant`), and host free RAM (Qdrant up, no crawl), exiting 0; `OPERATIONS.md` and `EXPERIMENTS.md` record the `.wslconfig` cap, free RAM, and drill duration. | live 2026-12-07 16:06 WIB: RESTORE DRILL: PASS, 0.8 s, 200/200 points, volume newsaggregator_qdrant verified, .wslconfig memory=16GB, free RAM 7.5/31.4 GB, exit 0 | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops67_acceptance.py -q`

## Out of scope
- `ChunkSearchRepository` port or adapters (P1-b), `chunk_index_queue` or reconciler (P1-c), vector backfill (P1-d);
- Any read or write cutover in crawler, web, or newsletter (Phase 2);
- Scheduling daily snapshot Task Scheduler / `run_scheduled_health_check.py` alerts (activated once P1-d populates `news_l1`/`news_l2`);
- Deleting `NEWS_L1/` or `NEWS_L2/`, or ONNX encoder work.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | -- | `--drill` leaves its snapshot file in `backups/qdrant/` when a step raises (the `finally` drops only the collection); `--restore` accepts a path outside `backups/qdrant/`. Neither is named by an AC | noted |

## Dev log (newest first, 1-3 lines per session)
- 2026-12-07 QA round 1 (HEAD 3b11aaf): Verify 3 passed; tests/unit 5152 passed, 6 skipped (no DB code or migration); red test file unchanged since 2e8f87c. AC4 re-run live 16:26 WIB (no crawl lock): 200/200 points, payloads identical, volume newsaggregator_qdrant verified, .wslconfig 16GB, free RAM 4.9/31.4 GB, elapsed 1.2 s, RESTORE DRILL: PASS, exit 0; no collection or snapshot left behind. OPERATIONS.md + EXPERIMENTS.md record cap, free RAM, duration. 8/8 mutants killed (scripts/experiments/qa_2026-12-07/mutants_sys291_ops67.py). Diff touches no Out of scope item (no snapshot task registered). PASS.
- 2026-12-07 r0: red 2e8f87c; qdrant v1.20.3 service + scripts/backup_qdrant.py (snapshot/--check/--restore/--drill). Owner: .wslconfig memory=16GB, applied by dev 16:04 (docker desktop stop killed Postgres -> WAL recovery 30 ms; clean order in OPERATIONS). Drill PASS 0.8 s. tests/unit 5152 passed, 6 skipped.

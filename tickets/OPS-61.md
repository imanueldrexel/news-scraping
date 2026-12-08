# OPS-61 (#530) -- Auto-start web server launcher (wait for Postgres, rotating logs) and Tailscale remote-access runbook
Status: qa-passed
Round: 1 / 3
Red commit: 9edbdc8
Contract frozen: 2026-11-26

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given Postgres fails the first 2 readiness probes and succeeds on the 3rd, when `wait_for_postgres` runs before timeout, then it returns `True` and `main()` invokes uvicorn single-worker bound to `127.0.0.1:8000` (`newscrawler.web.app:app`) returning its exit code. | `tests/unit/test_ops61_acceptance.py::test_ac1_wait_for_postgres_retries_and_launches_single_worker_uvicorn` | yes (QA 11-26: passed; 3/3 mutants killed; live subprocess probe verified retry, `RAG_WARM_AT_STARTUP=1`, log capture, and exit-code propagation) |
| AC2 | unit | Given Postgres remains unreachable past `WEB_DB_WAIT_TIMEOUT_S`, when `main()` runs, then it logs the timeout error, never launches uvicorn, and returns exit code `1`. | `tests/unit/test_ops61_acceptance.py::test_ac2_postgres_timeout_logs_error_skips_uvicorn_and_returns_1` | yes (QA 11-26: passed; 2/2 mutants killed; live probe on unbound port timed out, logged ERROR, skipped uvicorn, returned 1) |
| AC3 | unit | Given `WEB_LOG_DIR` points to a temp directory, when the launcher configures logging, then it creates the directory if missing and attaches a `RotatingFileHandler` for `<WEB_LOG_DIR>/web_server.log` with positive `maxBytes` and `backupCount >= 1`. | `tests/unit/test_ops61_acceptance.py::test_ac3_configure_logging_creates_dir_and_attaches_rotating_handler` | yes (QA 11-26: passed; 2/2 mutants killed; live check confirmed missing dir creation, `maxBytes=5242880`, `backupCount=5`) |
| AC4 | unit | Given `OPERATIONS.md`, when inspected for the remote web UI runbook, then it documents `scripts/run_web_server.py`, Task Scheduler on-login registration (`MultipleInstances=IgnoreNew`, restart on failure, battery flags), and `tailscale serve --bg 8000` over `127.0.0.1`. | `tests/unit/test_ops61_acceptance.py::test_ac4_operations_md_documents_launcher_task_scheduler_and_tailscale` | yes (QA 11-26: passed; 2/2 mutants killed; hygiene check 0 bare CRs / 0 control chars) |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops61_acceptance.py -q`

## Out of scope
- Changes to `newscrawler/web/app.py` (authentication, rate limiting, idle FAISS unload, or `/digests` routes)
- Telegram crash/down alerting or changes to `scripts/run_scheduled_health_check.py`
- Public internet exposure (`tailscale funnel`, Cloudflare Tunnel, ngrok, custom domains)
- Installing Tailscale or wrapping uvicorn in a Windows Service (NSSM/WinSW)

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| NIT-1 | 1 | NIT | — | `scripts/run_web_server.py:140`: when `sleep(delay)` wakes past `deadline`, `remaining == 0` falls back to `DB_PROBE_TIMEOUT_S` (5s) for one final probe before returning `False` | noted |
| NIT-2 | 1 | NIT | — | `scripts/run_web_server.py:68`: `os.getenv("WEB_LOG_DIR", DEFAULT_LOG_DIR)` does not fall back if `WEB_LOG_DIR=""` is explicitly set empty | noted |

## Dev log (newest first, 1-3 lines per session)
- 2026-11-26: Added `scripts/run_web_server.py` (cold-boot Postgres readiness polling with `WEB_DB_WAIT_TIMEOUT_S`, `RotatingFileHandler` at `<WEB_LOG_DIR>/web_server.log`, single-worker uvicorn on `127.0.0.1:8000` with `RAG_WARM_AT_STARTUP=1` streaming output to the log) and documented the Task Scheduler on-login registration and `tailscale serve --bg 8000` runbook in `OPERATIONS.md`. Verify (`4 passed in 0.33s`) green; `tests/unit` `4801 passed, 6 skipped, 2 failed` (only the 2 pre-existing `test_repo_hygiene` `FileNotFoundError` checks from unstaged `HANDOFF_*.md` deletions).

## QA round 1 (2026-11-26 14:18 WIB, HEAD fd0a9e8, red 9edbdc8) -- PASS
- Verify: `venv\Scripts\python.exe scripts/ticket.py verify OPS-61` -> `4 passed in 0.33s` (RC=0).
- `tests/unit`: `4801 passed, 6 skipped, 2 failed in 238.25s` (both failures are pre-existing `test_repo_hygiene.py` `FileNotFoundError` on unstaged local `HANDOFF_*.md` deletions; `OPERATIONS.md`, `tickets/OPS-61.md`, and `scripts/run_web_server.py` verified separately with 0 bare CRs and 0 control chars).
- `tests/integration`: not required (no DB schema, migration, or `newscrawler/` DB code changed).
- Red-test tampering check (`git diff 9edbdc8..HEAD -- tests/unit/test_ops61_acceptance.py`): empty (0 lines changed).
- Mutants (isolated temp copy): 9/9 killed (`M1_AC1_no_retry`, `M2_AC1_wrong_host`, `M3_AC1_swallow_exit_code`, `M4_AC2_ignore_timeout_and_launch`, `M5_AC2_no_error_log_on_timeout`, `M6_AC3_zero_backups`, `M7_AC3_skip_makedirs`, `M8_AC4_missing_tailscale_serve`, `M9_AC4_missing_multiple_instances`).
- Live probes: verified `build_uvicorn_cmd()` loopback single-worker command, real child subprocess with `RAG_WARM_AT_STARTUP=1` log streaming and non-zero exit code propagation (`rc=7`), real `probe_postgres()` against an unbound local port and timeout exit `1` without launching `subprocess.Popen`, and `configure_logging()` creating nested `WEB_LOG_DIR` with `RotatingFileHandler` (`5 MB`, `5` backups). Diff secret/security scan clean.
- Out of scope: verified clean — only `scripts/run_web_server.py`, `OPERATIONS.md`, `tests/unit/test_ops61_acceptance.py`, and `tickets/OPS-61.md` changed; `newscrawler/web/app.py` and `scripts/run_scheduled_health_check.py` untouched.

# OPS-61 (#530) -- Auto-start web server launcher (wait for Postgres, rotating logs) and Tailscale remote-access runbook
Status: in-qa
Round: 0 / 3
Red commit: 9edbdc8
Contract frozen: 2026-11-26

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given Postgres fails the first 2 readiness probes and succeeds on the 3rd, when `wait_for_postgres` runs before timeout, then it returns `True` and `main()` invokes uvicorn single-worker bound to `127.0.0.1:8000` (`newscrawler.web.app:app`) returning its exit code. | `tests/unit/test_ops61_acceptance.py::test_ac1_wait_for_postgres_retries_and_launches_single_worker_uvicorn` | yes |
| AC2 | unit | Given Postgres remains unreachable past `WEB_DB_WAIT_TIMEOUT_S`, when `main()` runs, then it logs the timeout error, never launches uvicorn, and returns exit code `1`. | `tests/unit/test_ops61_acceptance.py::test_ac2_postgres_timeout_logs_error_skips_uvicorn_and_returns_1` | yes |
| AC3 | unit | Given `WEB_LOG_DIR` points to a temp directory, when the launcher configures logging, then it creates the directory if missing and attaches a `RotatingFileHandler` for `<WEB_LOG_DIR>/web_server.log` with positive `maxBytes` and `backupCount >= 1`. | `tests/unit/test_ops61_acceptance.py::test_ac3_configure_logging_creates_dir_and_attaches_rotating_handler` | yes |
| AC4 | unit | Given `OPERATIONS.md`, when inspected for the remote web UI runbook, then it documents `scripts/run_web_server.py`, Task Scheduler on-login registration (`MultipleInstances=IgnoreNew`, restart on failure, battery flags), and `tailscale serve --bg 8000` over `127.0.0.1`. | `tests/unit/test_ops61_acceptance.py::test_ac4_operations_md_documents_launcher_task_scheduler_and_tailscale` | yes |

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

## Dev log (newest first, 1-3 lines per session)
- 2026-11-26: Added `scripts/run_web_server.py` (cold-boot Postgres readiness polling with `WEB_DB_WAIT_TIMEOUT_S`, `RotatingFileHandler` at `<WEB_LOG_DIR>/web_server.log`, single-worker uvicorn on `127.0.0.1:8000` with `RAG_WARM_AT_STARTUP=1` streaming output to the log) and documented the Task Scheduler on-login registration and `tailscale serve --bg 8000` runbook in `OPERATIONS.md`. Verify (`4 passed in 0.33s`) green; `tests/unit` `4801 passed, 6 skipped, 2 failed` (only the 2 pre-existing `test_repo_hygiene` `FileNotFoundError` checks from unstaged `HANDOFF_*.md` deletions).

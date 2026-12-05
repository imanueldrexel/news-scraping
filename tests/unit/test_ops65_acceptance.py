"""OPS-65 (#595): acceptance tests for 07:00 crawl peak memory sampler and ADR-040 trigger line."""
from datetime import datetime
import importlib.util
import os
import sys
from unittest.mock import MagicMock, patch

import psutil
import pytest


SCRIPTS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "scripts",
)
HEALTH_SCRIPT = os.path.join(SCRIPTS_DIR, "run_scheduled_health_check.py")
GIB = 1024 ** 3


def _mm():
    try:
        from newscrawler.tools import memory_monitor
    except ImportError:
        memory_monitor = None
    assert memory_monitor is not None, "OPS-65: newscrawler.tools.memory_monitor does not exist"
    return memory_monitor


def test_ac1_peak_memory_sampler_tracks_combined_and_per_process_peaks_and_tolerates_exit(monkeypatch):
    mm = _mm()
    E = mm.ProcessEntry

    tables = iter([
        [
            E(101, ["python.exe", "source_worker.py"], int(6.0 * GIB)),
            E(202, ["python.exe", "-m", "uvicorn", "newscrawler.web.app:app", "--port", "8000"], int(16.0 * GIB)),
            E(303, ["chrome.exe"], int(4.0 * GIB)),
        ],
        [
            E(101, ["python.exe", "source_worker.py"], int(9.5 * GIB)),
            E(202, ["python.exe", "-m", "uvicorn", "newscrawler.web.app:app", "--port", "8000"], int(17.0 * GIB)),
            E(303, ["chrome.exe"], int(5.0 * GIB)),
        ],
        [
            # pid 101 exited mid-run
            E(202, ["python.exe", "-m", "uvicorn", "newscrawler.web.app:app", "--port", "8000"], int(18.0 * GIB)),
            E(303, ["chrome.exe"], int(6.0 * GIB)),
        ],
    ])

    sampler = mm.PeakMemorySampler(
        crawl_pid_fn=lambda: 101,
        list_processes=lambda: next(tables),
    )
    for _ in range(3):
        sampler.sample()

    report = sampler.report()
    assert report.samples == 3
    assert report.peak_total_gb == pytest.approx(26.5)
    assert report.peak_crawl_gb == pytest.approx(9.5)
    assert report.peak_web_gb == pytest.approx(18.0)

    # Two uvicorn processes (e.g. Windows venv shim + child) sum their private commit cleanly.
    dual_web = [
        E(101, ["python.exe", "source_worker.py"], int(2.0 * GIB)),
        E(401, ["C:\\repo\\venv\\Scripts\\python.exe", "-m", "uvicorn", "newscrawler.web.app:app"], int(0.01 * GIB)),
        E(402, ["C:\\anaconda3\\python.exe", "-m", "uvicorn", "newscrawler.web.app:app", "--port", "8000"], int(16.5 * GIB)),
    ]
    sampler_dual = mm.PeakMemorySampler(crawl_pid_fn=lambda: 101, list_processes=lambda: dual_web)
    total, crawl, web = sampler_dual.sample()
    assert crawl == int(2.0 * GIB)
    assert web == int(0.01 * GIB) + int(16.5 * GIB)
    assert total == crawl + web

    # live_process_table tolerates psutil.NoSuchProcess mid-iteration.
    class _VanishedProc:
        @property
        def info(self):
            raise psutil.NoSuchProcess(999)

        @property
        def pid(self):
            raise psutil.NoSuchProcess(999)

    good_proc = MagicMock()
    good_proc.info = {
        "pid": 202,
        "cmdline": ["python.exe", "-m", "uvicorn", "newscrawler.web.app:app"],
        "memory_info": MagicMock(private=int(1.5 * GIB), rss=int(0.5 * GIB)),
    }

    def fake_iter(attrs=None):
        yield _VanishedProc()
        yield good_proc

    monkeypatch.setattr(psutil, "process_iter", fake_iter)
    entries = mm.live_process_table()
    assert len(entries) == 1
    assert entries[0].pid == 202
    assert entries[0].private_bytes == int(1.5 * GIB)


def test_ac2_adr040_trigger_health_line(monkeypatch, capsys):
    mm = _mm()

    assert mm.adr040_trigger_line(26.0, 25.1) == "ADR-040 trigger: MET (peak 26.0 / 25.1 GB)"
    assert mm.adr040_trigger_line(20.0, 25.1) == "ADR-040 trigger: not met (peak 20.0 / 25.1 GB)"
    assert mm.adr040_trigger_line(25.1, 25.1) == "ADR-040 trigger: not met (peak 25.1 / 25.1 GB)"
    assert mm.adr040_trigger_line(None, 25.1) == "ADR-040 trigger: no data"

    report = mm.PeakMemoryReport(
        samples=5,
        peak_total_bytes=int(26.5 * GIB),
        peak_crawl_bytes=int(9.5 * GIB),
        peak_web_bytes=int(18.0 * GIB),
    )
    note = mm.format_crawl_log_note(report)
    assert mm.parse_peak_gb(note) == pytest.approx(26.5, abs=0.01)
    assert mm.parse_peak_gb(None) is None

    assert mm.is_morning_crawl(datetime(2026, 12, 6, 7, 0)) is True
    assert mm.is_morning_crawl(datetime(2026, 12, 6, 19, 0)) is False
    assert mm.is_morning_crawl(datetime(2026, 12, 6, 21, 0)) is False

    if SCRIPTS_DIR not in sys.path:
        sys.path.insert(0, SCRIPTS_DIR)
    monkeypatch.setenv("FILTER_AUDIT_WEEKDAY", "-1")
    spec = importlib.util.spec_from_file_location("run_scheduled_health_check", HEALTH_SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    with patch.object(mod, "_hours_since_last_health_check", return_value=None), \
         patch("backup_db.newest_dump_age_hours", return_value=1.0), \
         patch.object(mod, "_orphaned_crawl_log_message", return_value=None), \
         patch.object(mod, "_adr040_trigger_line", return_value="ADR-040 trigger: MET (peak 26.0 / 25.1 GB)"), \
         patch.object(mod.subprocess, "run", return_value=MagicMock(returncode=0, stdout="ALL OK", stderr="")), \
         patch("notify_telegram.send"):
        rc = mod.main()

    assert rc == 0
    out = capsys.readouterr().out
    assert "ADR-040 trigger: MET (peak 26.0 / 25.1 GB)" in out

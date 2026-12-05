"""OPS-65 (#595): 07:00 crawl + web peak private commit sampler and ADR-040 trigger line."""
from dataclasses import dataclass
from datetime import datetime
import os
import re
import threading
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import psutil
from sqlalchemy import text


GIB = 1024 ** 3
ADR040_TRIGGER_GB = 25.1
SAMPLE_INTERVAL_S = 30.0
CRAWL_MEMORY_TASK = "crawl_memory"

_PEAK_TOTAL_RE = re.compile(r"\bpeak_total_gb=([0-9]+(?:\.[0-9]+)?)\b")


@dataclass(frozen=True)
class ProcessEntry:
    pid: int
    cmdline: Sequence[str]
    private_bytes: int
    rss_bytes: int = 0


@dataclass(frozen=True)
class PeakMemoryReport:
    samples: int
    peak_total_bytes: int
    peak_crawl_bytes: int
    peak_web_bytes: int

    @property
    def peak_total_gb(self) -> float:
        return self.peak_total_bytes / GIB

    @property
    def peak_crawl_gb(self) -> float:
        return self.peak_crawl_bytes / GIB

    @property
    def peak_web_gb(self) -> float:
        return self.peak_web_bytes / GIB


def is_web_process(cmdline: Sequence[str]) -> bool:
    """True when cmdline runs uvicorn against `newscrawler.web.app`."""
    if not cmdline:
        return False
    has_uvicorn = False
    has_app = False
    for tok in cmdline:
        low = (tok or "").lower()
        base = os.path.basename(low)
        if base.endswith(".exe"):
            base = base[:-4]
        if base == "uvicorn":
            has_uvicorn = True
        if "newscrawler.web.app" in low:
            has_app = True
    return has_uvicorn and has_app


def is_morning_crawl(now: datetime) -> bool:
    """07:00 crawl window (06:00-11:59 local); excludes 19:00 crawl and 21:00 nightly."""
    return 6 <= now.hour < 12


def live_process_table() -> List[ProcessEntry]:
    """Snapshot running processes with private commit and working set, ignoring vanished processes."""
    entries: List[ProcessEntry] = []
    for proc in psutil.process_iter(["pid", "cmdline", "memory_info"]):
        try:
            info = proc.info
            if not info:
                continue
            mi = info.get("memory_info")
            if mi is None:
                continue
            pid = int(info["pid"])
            cmdline = info.get("cmdline") or ()
            rss = int(getattr(mi, "rss", 0) or 0)
            priv = int(getattr(mi, "private", 0) or rss)
            entries.append(ProcessEntry(pid=pid, cmdline=cmdline, private_bytes=priv, rss_bytes=rss))
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    return entries


def web_process_stats(
    list_processes: Callable[[], Iterable[ProcessEntry]] = live_process_table,
) -> Dict[str, object]:
    """Return running `uvicorn newscrawler.web.app` pids and summed memory bytes."""
    pids: List[int] = []
    private_bytes = 0
    rss_bytes = 0
    for entry in list_processes():
        if is_web_process(entry.cmdline):
            pids.append(entry.pid)
            private_bytes += int(entry.private_bytes)
            rss_bytes += int(entry.rss_bytes)
    return {"pids": pids, "private_bytes": private_bytes, "rss_bytes": rss_bytes}


class PeakMemorySampler:
    """Periodically sample (crawl worker + web process) private commit and track peaks."""

    def __init__(
        self,
        crawl_pid_fn: Callable[[], Optional[int]],
        list_processes: Callable[[], Iterable[ProcessEntry]] = live_process_table,
    ):
        self._crawl_pid_fn = crawl_pid_fn
        self._list_processes = list_processes
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._samples = 0
        self._peak_total = 0
        self._peak_crawl = 0
        self._peak_web = 0

    def sample(self) -> Tuple[int, int, int]:
        crawl_pid = self._crawl_pid_fn()
        crawl_bytes = 0
        web_bytes = 0
        try:
            rows = list(self._list_processes())
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            rows = []
        for entry in rows:
            is_crawl = crawl_pid is not None and entry.pid == crawl_pid
            is_web = is_web_process(entry.cmdline)
            if is_crawl:
                crawl_bytes += int(entry.private_bytes)
            elif is_web:
                web_bytes += int(entry.private_bytes)
        total_bytes = crawl_bytes + web_bytes
        with self._lock:
            self._samples += 1
            if total_bytes > self._peak_total:
                self._peak_total = total_bytes
            if crawl_bytes > self._peak_crawl:
                self._peak_crawl = crawl_bytes
            if web_bytes > self._peak_web:
                self._peak_web = web_bytes
        return total_bytes, crawl_bytes, web_bytes

    def _run_loop(self, interval_s: float) -> None:
        while not self._stop_event.wait(interval_s):
            self.sample()

    def start(self, interval_s: float = SAMPLE_INTERVAL_S) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self.sample()
        self._thread = threading.Thread(
            target=self._run_loop,
            args=(interval_s,),
            name="crawl-memory-sampler",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> PeakMemoryReport:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None
        self.sample()
        return self.report()

    def report(self) -> PeakMemoryReport:
        with self._lock:
            return PeakMemoryReport(
                samples=self._samples,
                peak_total_bytes=self._peak_total,
                peak_crawl_bytes=self._peak_crawl,
                peak_web_bytes=self._peak_web,
            )


def format_crawl_log_note(report: PeakMemoryReport) -> str:
    return (
        f"peak_total_gb={report.peak_total_gb:.2f} "
        f"peak_crawl_gb={report.peak_crawl_gb:.2f} "
        f"peak_web_gb={report.peak_web_gb:.2f} "
        f"samples={report.samples}"
    )


def parse_peak_gb(note: Optional[str]) -> Optional[float]:
    if not note:
        return None
    m = _PEAK_TOTAL_RE.search(note)
    return float(m.group(1)) if m else None


def record_crawl_memory(session, report: PeakMemoryReport, started_at: datetime) -> None:
    """Persist one completed `crawl_memory` row to `crawl_log`."""
    session.execute(
        text(
            "INSERT INTO crawl_log (website, task, status, article_count, error_msg, started_at, finished_at) "
            "VALUES ('ALL', :task, 'completed', :samples, :note, :started, NOW())"
        ),
        {
            "task": CRAWL_MEMORY_TASK,
            "samples": report.samples,
            "note": format_crawl_log_note(report),
            "started": started_at,
        },
    )
    session.commit()


def latest_crawl_peak_gb(session) -> Optional[float]:
    """Return the latest recorded 07:00 peak total GB from `crawl_log`, or None."""
    note = session.execute(
        text(
            "SELECT error_msg FROM crawl_log "
            "WHERE task = :task AND status = 'completed' "
            "ORDER BY finished_at DESC NULLS LAST, log_id DESC LIMIT 1"
        ),
        {"task": CRAWL_MEMORY_TASK},
    ).scalar()
    return parse_peak_gb(note)


def adr040_trigger_line(peak_gb: Optional[float], trigger_gb: float = ADR040_TRIGGER_GB) -> str:
    """Format the ADR-040 memory trigger status line for the daily health check."""
    if peak_gb is None:
        return "ADR-040 trigger: no data"
    state = "MET" if peak_gb > trigger_gb else "not met"
    return f"ADR-040 trigger: {state} (peak {peak_gb:.1f} / {trigger_gb:.1f} GB)"

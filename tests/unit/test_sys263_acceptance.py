"""SYS-263 (#553): resumable $10 history run and weekly live timeline monitor with < 0.75 LB off switch.

Offline acceptance tests using fake DB sessions/clients and fake model providers (no DB, no network).
AC3 (monitor --once) is live; AC2/AC4/AC5 await owner SumoPod balance decision and 2 weekly runs.
"""
import pathlib
import re
import subprocess
import sys
import threading
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from typing import NamedTuple

import numpy as np
import pytest

from newscrawler.core import judge_panel as jp
from newscrawler.core import timeline_build
from newscrawler.core.extraction_provider import Completion

ROOT = pathlib.Path(__file__).resolve().parents[2]
WIB = timezone(timedelta(hours=7))


def _monitor_module():
    try:
        from newscrawler.core import timeline_monitor
    except ImportError:
        timeline_monitor = None
    assert timeline_monitor is not None, "SYS-263: newscrawler.core.timeline_monitor does not exist"
    return timeline_monitor


class _Sampled(NamedTuple):
    event_id: int
    entity_name: str
    item: dict
    key: str


class _CrawlLogClient:
    """Minimal fake SQLAlchemyClient recording `crawl_log` inserts and updates."""

    def __init__(self):
        self.logs = []
        self._next_id = 1

    @contextmanager
    def get_session(self):
        client = self

        class _Result:
            def __init__(self, val=None):
                self._val = val

            def scalar(self):
                return self._val

            def fetchall(self):
                return []

        class _Session:
            def execute(self, stmt, params=None):
                sql = str(stmt).strip()
                p = dict(params or {})
                if sql.upper().startswith("INSERT INTO CRAWL_LOG"):
                    lid = client._next_id
                    client._next_id += 1
                    client.logs.append({"log_id": lid, "task": p.get("t"), "status": "started",
                                        "article_count": None, "error_msg": None})
                    return _Result(lid)
                if sql.upper().startswith("UPDATE CRAWL_LOG"):
                    for row in client.logs:
                        if row["log_id"] == p.get("i"):
                            row["status"] = p.get("s")
                            row["article_count"] = p.get("c")
                            row["error_msg"] = p.get("e")
                    return _Result(None)
                return _Result(None)

            def commit(self):
                pass

        yield _Session()


class _FakeMonitorJudge:
    """Fake panel judge answering deterministically from the moment index in `Momen XXX`."""

    priced = True

    def __init__(self, name: str, pure_indices: set):
        self.name = name
        self.pure_indices = set(pure_indices)
        self.calls = 0
        self._lock = threading.Lock()

    def complete(self, prompt: str):
        m = re.search(r"Momen (\d{3})", prompt)
        assert m is not None, f"prompt missing synthetic marker: {prompt[:120]}"
        idx = int(m.group(1))
        label = "pure" if idx in self.pure_indices else "mixed"
        with self._lock:
            self.calls += 1
        return Completion(f'{{"label": "{label}", "why": "test"}}', 300, 14)


def _synthetic_moments(n: int = 100):
    return [
        _Sampled(
            event_id=1000 + i,
            entity_name="Bank Indonesia",
            item={
                "entity": "Bank Indonesia",
                "members": [
                    {"date": "2026-12-01", "source": "KOMPAS", "headline": f"Momen {i:03d} A", "lead": "Isi A."},
                    {"date": "2026-12-01", "source": "KONTAN", "headline": f"Momen {i:03d} B", "lead": "Isi B."},
                ],
            },
            key=f"monitor:202649:{1000 + i}",
        )
        for i in range(n)
    ]


# ── AC1: seeded read-only sampling & off switch at LB < 0.75 ─────────────────


def test_ac1_seeded_sample_is_reproducible_and_read_only():
    tm = _monitor_module()
    assert hasattr(tm, "sample_moments"), "timeline_monitor.sample_moments must exist (SYS-263)"

    executed = []
    candidates = [(100 + i, f"Entitas {i}") for i in range(12)]
    base_dt = datetime(2026, 12, 1, 9, 0, tzinfo=WIB)
    members_by_ev = {
        eid: [
            (eid, eid * 10 + 1, "KOMPAS", base_dt, f"Judul {eid} A", "Paragraf 1.\nParagraf 2."),
            (eid, eid * 10 + 2, "KONTAN", base_dt + timedelta(hours=2), f"Judul {eid} B", "Paragraf 1.\nParagraf 2."),
        ]
        for eid, _ in candidates
    }

    class _Res:
        def __init__(self, rows):
            self._rows = list(rows)

        def fetchall(self):
            return list(self._rows)

    class _ReadOnlySession:
        def execute(self, stmt, params=None):
            sql = str(stmt)
            low = sql.lower()
            assert not re.search(r"\b(insert|update|delete|create|drop|alter|truncate)\b", low), f"write SQL: {sql}"
            executed.append((sql, dict(params or {})))
            if "from event_members" in low:
                ids = list((params or {}).get("ids") or ())
                out = []
                for eid in ids:
                    out.extend(members_by_ev.get(eid, ()))
                return _Res(out)
            return _Res(candidates)

    sess = _ReadOnlySession()
    s1 = tm.sample_moments(sess, n=5, seed=202649)
    s2 = tm.sample_moments(sess, n=5, seed=202649)
    s3 = tm.sample_moments(sess, n=5, seed=202650)

    assert len(s1) == 5
    assert [m.event_id for m in s1] == [m.event_id for m in s2]
    assert s1 == s2
    assert [m.event_id for m in s1] != [m.event_id for m in s3]
    assert all(len(m.item["members"]) == 2 for m in s1)
    assert executed and all(
        s.lstrip().lower().startswith(("select", "with", "set local transaction_read_only")) for s, _ in executed
    )


def test_ac1_below_075_writes_flag_and_telegram_line_names_rates_and_flag(tmp_path):
    tm = _monitor_module()
    assert hasattr(tm, "run_monitor"), "timeline_monitor.run_monitor must exist (SYS-263)"

    guide = (ROOT / jp.MOMENT.guide).read_text(encoding="utf-8")
    # deepseek 80/100 (0.800), glm 82/100 (0.820), strict-AND 78/100 (0.780) -> Wilson 95% LB ~0.705 < 0.75
    judges = [
        _FakeMonitorJudge("deepseek-v4-flash", set(range(0, 80))),
        _FakeMonitorJudge("glm-5.3-flash", set(range(2, 84))),
    ]
    panel = jp.Panel(jp.MOMENT, judges, lambda *a: None, guide)
    client = _CrawlLogClient()
    flag = tmp_path / "timeline_off.flag"
    notified = []

    res = tm.run_monitor(
        client,
        seed=202649,
        sample_size=100,
        panel=panel,
        flag_path=flag,
        notify=notified.append,
        moments=_synthetic_moments(100),
    )

    assert res.n == 100
    assert res.strict_pure == 78
    assert res.wilson_lb < 0.75
    assert res.off_flag_written is True
    assert flag.exists()
    assert "0.75" in flag.read_text(encoding="utf-8")

    assert len(notified) == 1
    line = notified[0]
    assert "0.800" in line and "0.820" in line and "0.780" in line
    assert "deepseek" in line.lower() and "glm" in line.lower()
    assert "timeline_off.flag" in line

    assert len(client.logs) == 1
    row = client.logs[0]
    assert row["task"] == "timeline_monitor" and row["status"] == "completed"
    assert row["article_count"] == 100
    assert "lb=" in (row["error_msg"] or "").lower()


def test_ac1_at_or_above_075_leaves_flag_absent_or_present_and_reports_rates(tmp_path):
    tm = _monitor_module()
    assert hasattr(tm, "run_monitor"), "timeline_monitor.run_monitor must exist (SYS-263)"

    guide = (ROOT / jp.MOMENT.guide).read_text(encoding="utf-8")
    # deepseek 88/100 (0.880), glm 90/100 (0.900), strict-AND 86/100 (0.860) -> Wilson 95% LB ~0.793 >= 0.75
    def _make_panel():
        judges = [
            _FakeMonitorJudge("deepseek-v4-flash", set(range(0, 88))),
            _FakeMonitorJudge("glm-5.3-flash", set(range(2, 92))),
        ]
        return jp.Panel(jp.MOMENT, judges, lambda *a: None, guide)

    # Case A: flag absent -> remains absent
    flag_absent = tmp_path / "absent.flag"
    notified_a = []
    res_a = tm.run_monitor(
        _CrawlLogClient(),
        seed=202649,
        sample_size=100,
        panel=_make_panel(),
        flag_path=flag_absent,
        notify=notified_a.append,
        moments=_synthetic_moments(100),
    )
    assert res_a.n == 100 and res_a.strict_pure == 86 and res_a.wilson_lb >= 0.75
    assert res_a.off_flag_written is False
    assert not flag_absent.exists()
    assert "0.880" in notified_a[0] and "0.900" in notified_a[0] and "0.860" in notified_a[0]
    assert "deepseek" in notified_a[0].lower() and "glm" in notified_a[0].lower()
    assert "timeline_off.flag" not in notified_a[0]

    # Case B: flag already present -> monitor leaves it in place
    flag_present = tmp_path / "present.flag"
    flag_present.write_text("pre-existing", encoding="utf-8")
    res_b = tm.run_monitor(
        _CrawlLogClient(),
        seed=202649,
        sample_size=100,
        panel=_make_panel(),
        flag_path=flag_present,
        notify=lambda _m: None,
        moments=_synthetic_moments(100),
    )
    assert res_b.off_flag_written is False
    assert flag_present.exists() and flag_present.read_text(encoding="utf-8") == "pre-existing"


def test_ac1_monitor_constants_and_cli_contract():
    tm = _monitor_module()
    assert tm.OFF_LB_THRESHOLD == 0.75
    assert tm.SAMPLE_SIZE == 100
    assert tm.MAX_SPEND_USD == 0.05
    assert tm.TASK == "timeline_monitor"
    assert pathlib.Path(tm.FLAG_PATH) == ROOT / "timeline_off.flag"
    assert (ROOT / "scripts" / "monitor_timeline.py").exists(), "scripts/monitor_timeline.py must exist (SYS-263)"


# ── AC2: resumable history run, top-460 first, newest first, budget capped ───


def test_ac2_history_orders_top460_first_newest_first_resumes_without_double_pay_and_caps_budget(tmp_path, monkeypatch):
    assert hasattr(timeline_build, "run_history"), "timeline_build.run_history must exist (SYS-263)"
    assert hasattr(timeline_build, "HISTORY_TOP_ENTITIES"), "timeline_build.HISTORY_TOP_ENTITIES must exist (SYS-263)"
    assert timeline_build.HISTORY_TOP_ENTITIES == 460

    # CLI validation checks (never invoke live DB or API)
    bad_budget = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "build_timeline.py"), "--budget", "5"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert bad_budget.returncode == 2
    bad_combo = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "build_timeline.py"), "--history", "--day", "2026-12-01"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert bad_combo.returncode == 2

    from newscrawler.core import event_judge

    day_new = date(2026, 12, 2)
    day_old = date(2026, 12, 1)
    day_extra = date(2026, 11, 30)

    # 3 articles on day_old sharing an entity (10) and close vectors so 3 atoms -> >= 2 judge calls
    _BODIES = {
        101: "Rapat dewan gubernur membahas suku bunga acuan dan likuiditas perbankan nasional hari ini.",
        201: "Pernyataan resmi pertama mengenai kebijakan moneter kuartal keempat disampaikan di Jakarta.",
        202: "Analisis pasar modal menyoroti pergerakan indeks saham gabungan serta arus dana asing.",
        203: "Pelaku industri perbankan menyiapkan langkah antisipasi penyesuaian tarif layanan digital.",
        301: "Laporan tahunan sektor energi mencatat peningkatan produksi batu bara di Kalimantan Timur.",
    }

    _TAGS = {101: "Alfa", 201: "Beta", 202: "Gamma", 203: "Delta", 301: "Epsilon"}

    def _make_row(sid: int, d: date, eid: int = 10):
        ename = "Bank Sentral" if eid == 10 else "Pertambangan Nusantara"
        return timeline_build._Row(
            sid,
            f"SRC{sid % 3}",
            datetime(d.year, d.month, d.day, 9, sid % 10, tzinfo=WIB),
            f"Berita {_TAGS[sid]} {ename}",
            _BODIES[sid],
            _BODIES[sid],
            {eid: ename, 999: "Otoritas"},
        )

    windows_seen = []

    def fake_top_ids(_session, limit=460):
        return [10]

    def fake_article_days(_session, entity_ids=None):
        if entity_ids is not None:
            return [day_new, day_old]
        return [day_new, day_old, day_extra]

    def fake_load_window(_session, day, entity_ids=None):
        windows_seen.append(("top460" if entity_ids is not None else "all", day))
        if entity_ids is not None:
            if day == day_new:
                return [_make_row(101, day_new, 10)]
            if day == day_old:
                return [_make_row(201, day_old, 10), _make_row(202, day_old, 10), _make_row(203, day_old, 10)]
            return []
        if day == day_extra:
            return [_make_row(301, day_extra, 20)]
        return []

    monkeypatch.setattr(timeline_build, "top_entity_ids", fake_top_ids)
    monkeypatch.setattr(timeline_build, "article_days", fake_article_days)
    monkeypatch.setattr(timeline_build, "_load_window", fake_load_window)
    monkeypatch.setattr(timeline_build, "_frozen_members", lambda _s, _ids: set())
    monkeypatch.setattr(timeline_build, "_persist", lambda _s, units, _m: [(i + 1, u) for i, u in enumerate(units)])
    monkeypatch.setattr(timeline_build, "_freeze", lambda _s, _d: 0)
    monkeypatch.setattr(timeline_build, "rebuild_entity_events", lambda _s: 3)

    # Identical unit vectors so all 3 atoms in day_old form one connected component (if cut=0.00 keeps them separate)
    def fake_embed(texts):
        return np.tile(np.asarray([1.0, 0.0, 0.0], dtype=np.float32), (len(texts), 1))

    encoder = {"model": "test-enc", "revision": "rev1", "dim": 3}

    class _CrashAfterOneProvider:
        name = "deepseek-v4-flash"
        priced = True

        def __init__(self, fail_on_call=None):
            self.calls = 0
            self._attempts = 0
            self.fail_on_call = fail_on_call
            self._lock = threading.Lock()

        def complete(self, prompt: str):
            with self._lock:
                self._attempts += 1
                n = self._attempts
            if self.fail_on_call is not None and n >= self.fail_on_call:
                raise KeyboardInterrupt("simulated SIGTERM kill")
            with self._lock:
                self.calls += 1
            return Completion('{"label": "different", "why": "distinct"}', 300, 12)

    store = event_judge.MemoryStore()
    total_spent = {"usd": 0.0}

    def log_usage(_key, _inp, _out, usd):
        total_spent["usd"] += usd

    client = _CrawlLogClient()
    vec_dir = str(tmp_path / "vec")
    budget = 10.0

    # Run 1: completes day_new ("top460", 12-02), caches 1st pair on day_old, crashes on 2nd call
    p1 = _CrashAfterOneProvider(fail_on_call=2)
    j1 = event_judge.PairJudge(p1, store, log_usage, cap=budget)
    with pytest.raises(KeyboardInterrupt, match="simulated SIGTERM kill"):
        timeline_build.run_history(
            client,
            budget=budget,
            encoder=encoder,
            embed=fake_embed,
            vec_dir=vec_dir,
            judge=j1,
            spend_fn=lambda: total_spent["usd"],
        )
    assert windows_seen == [("top460", day_new), ("top460", day_old)]
    assert p1.calls == 1
    assert client.logs[-1]["status"] == "failed"

    # Run 2 (restart): skips completed day_new, hits cache for day_old's 1st pair (0 extra calls), finishes cleanly
    windows_seen.clear()
    p2 = _CrashAfterOneProvider(fail_on_call=None)
    j2 = event_judge.PairJudge(p2, store, log_usage, cap=budget)
    counts = timeline_build.run_history(
        client,
        budget=budget,
        encoder=encoder,
        embed=fake_embed,
        vec_dir=vec_dir,
        judge=j2,
        spend_fn=lambda: total_spent["usd"],
    )

    assert ("top460", day_new) not in windows_seen
    assert windows_seen[0] == ("top460", day_old)
    assert ("all", day_extra) in windows_seen
    # 3 distinct pairs on day_old: 1 already cached in run 1 -> at most 2 new calls in run 2, total 3 calls (no double pay)
    assert p1.calls == 1 and p2.calls == 2
    assert len(store._rows) == 3
    assert total_spent["usd"] <= budget
    assert counts.total_history_spend_usd <= budget
    assert client.logs[-1]["task"] == "timeline"
    assert client.logs[-1]["status"] == "completed"
    note = client.logs[-1]["error_msg"] or ""
    assert "mode=history" in note and "runtime_s=" in note and "articles=" in note

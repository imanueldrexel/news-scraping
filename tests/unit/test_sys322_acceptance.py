"""SYS-322 (#682): acceptance tests for event_type ADR-035 judge-panel evaluation and alert-eligibility manifest."""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

from newscrawler.core import judge_panel as jp
from newscrawler.core.extraction_provider import Completion
from newscrawler.core.knowledge_extractor import EVENT_TYPES


ROOT = Path(__file__).resolve().parents[2]
JUDGE_PANEL_SCRIPT = ROOT / "scripts" / "judge_panel.py"
EVAL_SCRIPT = ROOT / "scripts" / "eval_event_type_precision.py"
GUIDE_PATH = ROOT / "data" / "intel_eval" / "event_type_guide.md"
ANCHORS_PATH = ROOT / "data" / "intel_eval" / "event_type_anchors.json"
MANIFEST_PATH = ROOT / "data" / "intel_eval" / "event_type_eligibility.json"


def _load_module(name: str, path: Path):
    assert path.exists(), f"{path} does not exist"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class _FakeJudge:
    def __init__(self, name: str, text: str):
        self.name, self.text, self.priced = name, text, True

    def complete(self, prompt: str):
        return Completion(self.text, 100, 10)


class _FakeCursor:
    def __init__(self, readonly_value: str):
        self.readonly_value = readonly_value
        self.queries = []

    def execute(self, sql: str):
        self.queries.append(sql)

    def fetchone(self):
        return (self.readonly_value,)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _FakeConn:
    def __init__(self, readonly_value: str = "on"):
        self.session_kwargs = None
        self.readonly_value = readonly_value

    def set_session(self, **kwargs):
        self.session_kwargs = kwargs

    def cursor(self):
        return _FakeCursor(self.readonly_value)


def _synthetic_mentions(per_class: int = 5):
    rows = []
    mid = 1000
    for et in EVENT_TYPES:
        for i in range(per_class):
            mid += 1
            rows.append(
                {
                    "mention_id": mid,
                    "sitemap_id": mid * 10,
                    "entity_name": f"Entitas {et} {i}",
                    "event_type": et,
                    "date": "2026-12-10",
                    "source": "KONTAN",
                    "headline": f"Berita {et} contoh ke-{i}",
                    "lead": f"Isi ringkas artikel {et} ke-{i} untuk pengujian.",
                }
            )
    return rows


def test_ac1_judge_panel_event_type_task_and_constructed_anchors():
    jp_script = _load_module("judge_panel_script_sys322", JUDGE_PANEL_SCRIPT)

    assert "event_type" in jp.TASKS, "scripts/judge_panel.py did not register 'event_type' task"
    task = jp.TASKS["event_type"]
    assert task.labels == ("correct", "wrong")
    assert task.failing == "wrong"
    assert task.guide == "data/intel_eval/event_type_guide.md"
    assert GUIDE_PATH.exists(), f"{GUIDE_PATH} does not exist"
    assert ANCHORS_PATH.exists(), f"{ANCHORS_PATH} does not exist"

    for a, b in (
        ("correct", "wrong"),
        ("wrong", "correct"),
        ("correct", "unsure"),
        ("unsure", "correct"),
        ("correct", None),
        (None, None),
    ):
        assert jp.combine(task, {"deepseek": a, "glm": b}).label == "wrong"
    assert jp.combine(task, {"deepseek": "correct", "glm": "correct"}).label == "correct"

    panel_fail = jp.Panel(
        task,
        [_FakeJudge("deepseek", '{"label": "correct", "why": "ok"}'), _FakeJudge("glm", "not json")],
        log_usage=lambda *a: None,
    )
    sample_item = {
        "event_type": "earnings_report",
        "entity_name": "PT Bank Central Asia Tbk",
        "date": "2026-12-10",
        "source": "KONTAN",
        "headline": "Laba Bersih BBCA Naik 12% di Kuartal III",
        "lead": "PT Bank Central Asia Tbk mencatatkan pertumbuhan laba bersih 12 persen yoy.",
    }
    assert panel_fail.judge(sample_item, key="k").label == "wrong"

    items, anchors = jp_script.event_type_anchors()
    assert len(anchors) >= jp.MIN_ANCHORS, f"need >= {jp.MIN_ANCHORS} anchors, got {len(anchors)}"
    failing_count = sum(a.label == task.failing for a in anchors)
    assert failing_count >= jp.MIN_FAILING_ANCHORS, (
        f"need >= {jp.MIN_FAILING_ANCHORS} failing anchors, got {failing_count}"
    )
    assert all(a.labeller == "constructed" for a in anchors), "anchors must be constructed (zero owner hand-labelling)"

    for a in anchors:
        assert a.item_id in items
        it = items[a.item_id]
        assert it["event_type"] in EVENT_TYPES
        assert it["headline"].strip()
        assert it["lead"].strip()
        prompt = task.prompt("GUIDE", it)
        assert it["event_type"] in prompt

    rubber_stamp = {a.item_id: jp.Verdict("correct", "always") for a in anchors}
    cal_rubber = jp.calibrate(task, rubber_stamp, anchors)
    assert not jp.calibrated(cal_rubber, task), "rubber-stamp judge must fail calibration"

    perfect = {a.item_id: jp.Verdict(a.label, "exact") for a in anchors}
    cal_perfect = jp.calibrate(task, perfect, anchors)
    assert cal_perfect.agreement >= jp.MIN_AGREEMENT
    assert cal_perfect.kappa is not None and cal_perfect.kappa >= jp.MIN_KAPPA
    assert cal_perfect.recall >= jp.MIN_FAILING_RECALL
    assert jp.calibrated(cal_perfect, task)


def test_ac1_dry_run_deterministic_sampling_and_zero_spend(tmp_path):
    mod = _load_module("eval_event_type_precision_sys322", EVAL_SCRIPT)
    fixtures = _synthetic_mentions(per_class=5)

    draw_a = mod.stratified_sample(fixtures, sample_size=32, seed=20261219)
    draw_b = mod.stratified_sample(fixtures, sample_size=32, seed=20261219)
    draw_c = mod.stratified_sample(fixtures, sample_size=32, seed=20261220)

    assert len(draw_a) == 32
    assert [r["mention_id"] for r in draw_a] == [r["mention_id"] for r in draw_b]
    assert [r["mention_id"] for r in draw_a] != [r["mention_id"] for r in draw_c]

    per_class = {}
    for r in draw_a:
        per_class[r["event_type"]] = per_class.get(r["event_type"], 0) + 1
    assert set(per_class.keys()) == set(EVENT_TYPES)
    assert all(cnt == 2 for cnt in per_class.values())

    fixtures_path = tmp_path / "fixtures.json"
    fixtures_path.write_text(json.dumps(fixtures), encoding="utf-8")
    manifest_out = tmp_path / "dry_manifest.json"

    proc = subprocess.run(
        [
            sys.executable,
            str(EVAL_SCRIPT),
            "--dry-run",
            "--seed",
            "20261219",
            "--sample",
            "32",
            "--fixtures",
            str(fixtures_path),
            "--manifest-out",
            str(manifest_out),
        ],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    assert proc.returncode == 0, f"dry-run failed: {proc.stdout}\n{proc.stderr}"
    combined = proc.stdout + proc.stderr
    assert "$0.0000" in combined or "spend=$0" in combined


def test_ac2_wilson_lower_bound_readonly_and_spend_cap_guard(tmp_path):
    mod = _load_module("eval_event_type_precision_sys322", EVAL_SCRIPT)

    assert mod.MAX_SPEND_USD == 1.50
    assert mod.wilson_lower(0, 0) == 0.0
    assert mod.wilson_lower(170, 200) >= 0.80
    assert mod.wilson_lower(169, 200) < 0.80

    conn_ok = _FakeConn("on")
    mod.enforce_readonly_connection(conn_ok)
    assert conn_ok.session_kwargs == {"readonly": True, "autocommit": True}

    conn_bad = _FakeConn("off")
    try:
        mod.enforce_readonly_connection(conn_bad)
        assert False, "expected RuntimeError when transaction_read_only is off"
    except RuntimeError:
        pass

    fixtures_path = tmp_path / "fixtures.json"
    fixtures_path.write_text(json.dumps(_synthetic_mentions(per_class=2)), encoding="utf-8")
    proc = subprocess.run(
        [
            sys.executable,
            str(EVAL_SCRIPT),
            "--dry-run",
            "--max-usd",
            "2.00",
            "--fixtures",
            str(fixtures_path),
        ],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    assert proc.returncode != 0, "max-usd above $1.50 cap must be rejected"


def test_ac3_eligibility_manifest_browse_only_exclusion():
    mod = _load_module("eval_event_type_precision_sys322", EVAL_SCRIPT)

    per_class_counts = {et: {"n": 12, "correct": 12} for et in EVENT_TYPES}
    per_class_counts["earnings_report"] = {"n": 40, "correct": 40}
    per_class_counts["crime"] = {"n": 40, "correct": 39}
    per_class_counts["other"] = {"n": 12, "correct": 6}

    manifest = mod.build_eligibility_manifest(
        per_class_counts=per_class_counts,
        macro_correct=215,
        macro_n=248,
        calibration={"calibrated": True, "agreement": 0.95, "kappa": 0.90, "recall": 0.95, "n": 40, "failing_n": 20},
        seed=20261219,
        sample_size=248,
        guide_sha256="deadbeef",
        spend_usd=0.05,
    )

    eligible = set(mod.get_alert_eligible_event_types(manifest))
    assert "earnings_report" in eligible
    assert "crime" in eligible
    assert "other" not in eligible

    for et in EVENT_TYPES:
        entry = manifest["classes"][et]
        if entry["wilson_lb_95"] >= mod.ALERT_ELIGIBILITY_BAR:
            assert entry["status"] == "alert_eligible"
            assert entry["alert_eligible"] is True
            assert mod.is_alert_eligible(et, manifest) is True
        else:
            assert entry["status"] == "browse_only"
            assert entry["alert_eligible"] is False
            assert mod.is_alert_eligible(et, manifest) is False

    assert mod.is_alert_eligible("nonexistent_class", manifest) is False

    assert MANIFEST_PATH.exists(), f"frozen eligibility manifest missing at {MANIFEST_PATH}"
    frozen = mod.load_eligibility_manifest(MANIFEST_PATH)
    assert set(frozen["classes"].keys()) == set(EVENT_TYPES)
    for et, entry in frozen["classes"].items():
        if entry["wilson_lb_95"] < mod.ALERT_ELIGIBILITY_BAR:
            assert entry["status"] == "browse_only"
            assert entry["alert_eligible"] is False
            assert mod.is_alert_eligible(et, frozen) is False
        else:
            assert entry["status"] == "alert_eligible"
            assert entry["alert_eligible"] is True
            assert mod.is_alert_eligible(et, frozen) is True

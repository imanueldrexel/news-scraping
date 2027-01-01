"""SYS-329 (#690, ADR-044 / ADR-035): Acceptance tests for byline normalization, judge panel task, and eval script."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load_script(name: str, rel_path: str):
    path = ROOT / rel_path
    assert path.exists(), f"Missing script: {path}"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_ac1_normalize_byline_wrappers_desk_wire_initials_and_determinism():
    """AC1: normalize_byline() handles empty arrays, multiline/pipe editor wrappers, Sumber wrappers, desk/wire/initials, and deterministic (canonical_name, outlet)."""
    from newscrawler.core.byline_normalizer import normalize_byline

    # 1. Empty JSONB array -> empty list
    assert normalize_byline([], "ANTARANEWS") == []
    assert normalize_byline(None, "CNBC") == []

    # 2. Multiline "Penulis: ... \n\n Editor: ..." strips editor and Penulis wrapper
    res_multiline = normalize_byline(["Penulis: Budi \n\n Editor: Tim Sari"], "PIKIRANRAKYAT")
    assert len(res_multiline) == 1
    assert res_multiline[0].canonical_name == "Budi"
    assert res_multiline[0].outlet == "PIKIRANRAKYAT"
    assert res_multiline[0].is_desk_or_wire is False

    # 3. "Sumber:  Reuters" strips Sumber wrapper and flags is_desk_or_wire=True
    res_source = normalize_byline(["Sumber:  Reuters"], "KONTAN")
    assert len(res_source) == 1
    assert res_source[0].is_desk_or_wire is True
    assert "sumber" not in res_source[0].canonical_name.lower()
    assert res_source[0].canonical_name == "Reuters"
    assert res_source[0].outlet == "KONTAN"

    # 4. Generic desk "Tim detikFinance" flags is_desk_or_wire=True
    res_desk = normalize_byline(["Tim detikFinance"], "DETIK")
    assert len(res_desk) == 1
    assert res_desk[0].is_desk_or_wire is True
    assert res_desk[0].outlet == "DETIK"

    # 5. Initials "(DH/MT)" flags is_desk_or_wire=True
    res_initials = normalize_byline(["(DH/MT)"], "IDNFINANCIALS")
    assert len(res_initials) == 1
    assert res_initials[0].is_desk_or_wire is True
    assert res_initials[0].outlet == "IDNFINANCIALS"

    # 6. Pipe-delimited "Reporter: Budi | Editor: Sari" strips Editor and Reporter wrapper
    res_pipe = normalize_byline(["Reporter: Budi | Editor: Sari"], "DETIK")
    assert len(res_pipe) == 1
    assert res_pipe[0].canonical_name == "Budi"
    assert res_pipe[0].outlet == "DETIK"
    assert res_pipe[0].is_desk_or_wire is False

    # 7. Mixed array with source + individual keeps both with accurate flags
    res_mixed = normalize_byline(["Sumber:  Reuters", "Yudho Winarto"], "KONTAN")
    by_name = {r.canonical_name: r for r in res_mixed}
    assert by_name["Reuters"].is_desk_or_wire is True
    assert by_name["Yudho Winarto"].is_desk_or_wire is False

    # 8. Duplicate author entries in one JSONB array deduplicate deterministically
    res_dup = normalize_byline(["Hasbi Maulana", "Hasbi Maulana"], "KONTAN")
    assert len(res_dup) == 1
    assert (res_dup[0].canonical_name, res_dup[0].outlet) == ("Hasbi Maulana", "KONTAN")

    # 9. Same name across two outlets stays strictly outlet-scoped (no cross-outlet merging)
    a = normalize_byline(["Budi Santoso"], "KONTAN")[0]
    b = normalize_byline(["Budi Santoso"], "detik")[0]
    assert (a.canonical_name, a.outlet) == ("Budi Santoso", "KONTAN")
    assert (b.canonical_name, b.outlet) == ("Budi Santoso", "DETIK")
    assert (a.canonical_name, a.outlet) != (b.canonical_name, b.outlet)


def test_ac3_byline_norm_judge_panel_registration_and_anchors():
    """AC3 (offline): judge_panel.py registers byline_norm with guide and >= 30 constructed anchors (>= 10 failing)."""
    from newscrawler.core import judge_panel as jp

    jp_script = _load_script("judge_panel_script_sys329", "scripts/judge_panel.py")
    assert "byline_norm" in jp.TASKS
    task = jp.TASKS["byline_norm"]
    assert task.guide == "data/intel_eval/byline_norm_guide.md"
    guide_path = ROOT / task.guide
    assert guide_path.exists(), f"Missing guide: {guide_path}"
    guide_text = guide_path.read_text(encoding="utf-8")
    assert len(guide_text.strip()) > 200

    anchor_items, anchors = jp_script.byline_norm_anchors()
    assert len(anchors) >= 30
    failing = [a for a in anchors if a.label == task.failing]
    assert len(failing) >= 10
    assert all(a.labeller == "constructed" for a in anchors)
    assert set(anchor_items) == {a.item_id for a in anchors}

    # Verify prompt renders for every anchor
    for item_id, item in anchor_items.items():
        prompt = task.prompt(guide_text, item)
        assert item["canonical_name"] in prompt
        assert item["source"] in prompt

    # Calibration gate: perfect verdicts pass; rubber-stamp fails
    perfect = {a.item_id: jp.Verdict(a.label, "ok") for a in anchors}
    assert jp.calibrated(jp.calibrate(task, perfect, anchors), task)
    rubber = {a.item_id: jp.Verdict("correct", "rubber") for a in anchors}
    assert not jp.calibrated(jp.calibrate(task, rubber, anchors), task)


def test_ac3_eval_script_readonly_guard_and_spend_cap():
    """AC3 (offline safety): eval_byline_normalization.py enforces readonly Postgres, <= $1.50 cap, and 95% Wilson LB."""
    mod = _load_script("eval_byline_norm_sys329", "scripts/eval_byline_normalization.py")

    assert mod.MAX_SPEND_USD == pytest.approx(1.50)
    assert mod.PRECISION_WILSON_LB_BAR == pytest.approx(0.90)

    # Wilson 95% one-sided LB boundary check: 187/200 (13 errors, 93.5%) passes >= 0.90; 186/200 fails
    assert mod.wilson_lower(187, 200) >= 0.90
    assert mod.wilson_lower(186, 200) < 0.90

    # Readonly connection guard must call set_session(readonly=True, autocommit=True) and check SHOW transaction_read_only
    calls = []

    class _FakeCursor:
        def __init__(self, ro_val):
            self.ro_val = ro_val

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql):
            calls.append(sql)

        def fetchone(self):
            return (self.ro_val,)

    class _FakeConn:
        def __init__(self, ro_val):
            self.ro_val = ro_val
            self.session_kwargs = None

        def set_session(self, **kwargs):
            self.session_kwargs = kwargs

        def cursor(self):
            return _FakeCursor(self.ro_val)

    ok_conn = _FakeConn("on")
    mod.enforce_readonly_connection(ok_conn)
    assert ok_conn.session_kwargs == {"readonly": True, "autocommit": True}
    assert any("transaction_read_only" in c for c in calls)

    bad_conn = _FakeConn("off")
    with pytest.raises(RuntimeError):
        mod.enforce_readonly_connection(bad_conn)

    # Reject spend cap > $1.50
    rc = mod.main(["--dry-run", "--max-usd", "2.00"])
    assert rc == 2

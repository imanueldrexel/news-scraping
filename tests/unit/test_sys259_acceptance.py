"""SYS-259 (#549, ADR-036 build lane 1/5): acceptance tests for the nightly event vectors and the shared central rule.

AC1: EVENT_VEC day files refuse to mix encoder revisions and are written by temp file + rename.
AC2 (unit half): /entitas imports the central-article rule from core.entity_central (the live half is
scripts/check_entity_central_parity.py).
AC3 (unit half): the migration is registered in MIGRATIONS and listed in CLAUDE.md.
"""
import ast
import os
import re
from datetime import date

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ENCODER_A = {"model": "intfloat/multilingual-e5-large", "revision": "rev-a", "prefix": "query: ",
             "max_seq_length": 256}
ENCODER_B = dict(ENCODER_A, revision="rev-b")
DAY = date(2026, 11, 28)


def _vectors():
    try:
        from newscrawler.core import event_vectors
    except ImportError:
        event_vectors = None
    assert event_vectors is not None, "SYS-259: newscrawler.core.event_vectors does not exist"
    return event_vectors


def _central():
    try:
        from newscrawler.core import entity_central
    except ImportError:
        entity_central = None
    assert entity_central is not None, "SYS-259: newscrawler.core.entity_central does not exist"
    return entity_central


def _files(directory):
    return sorted(os.listdir(directory))


def test_ac1_day_file_round_trips_ids_and_vectors(tmp_path):
    ev = _vectors()
    ids = np.array([7, 3], dtype=np.int64)
    vectors = np.array([[1.0, 0.0], [0.0, 1.0]], dtype=np.float32)
    ev.write_day(str(tmp_path), DAY, ids, vectors, ENCODER_A)
    assert "20261128.npz" in _files(tmp_path) and "encoder.json" in _files(tmp_path)
    got_ids, got_vectors = ev.read_day(str(tmp_path), DAY, ENCODER_A)
    assert got_ids.tolist() == [7, 3]
    assert np.allclose(got_vectors, vectors, atol=1e-3)


def test_ac1_another_encoder_revision_raises_on_write_and_writes_nothing(tmp_path):
    ev = _vectors()
    ev.write_day(str(tmp_path), DAY, np.array([1]), np.array([[1.0, 0.0]]), ENCODER_A)
    before = {f: open(tmp_path / f, "rb").read() for f in _files(tmp_path)}
    with pytest.raises(ev.EncoderMismatchError):
        ev.write_day(str(tmp_path), date(2026, 11, 29), np.array([2]), np.array([[0.0, 1.0]]), ENCODER_B)
    with pytest.raises(ev.EncoderMismatchError):
        ev.write_day(str(tmp_path), DAY, np.array([9]), np.array([[0.0, 1.0]]), ENCODER_B)
    assert {f: open(tmp_path / f, "rb").read() for f in _files(tmp_path)} == before


def test_ac1_another_encoder_revision_raises_on_read(tmp_path):
    ev = _vectors()
    ev.write_day(str(tmp_path), DAY, np.array([1]), np.array([[1.0, 0.0]]), ENCODER_A)
    with pytest.raises(ev.EncoderMismatchError):
        ev.read_day(str(tmp_path), DAY, ENCODER_B)


def test_ac1_a_day_with_no_encoder_json_is_refused_on_read(tmp_path):
    ev = _vectors()
    np.savez(tmp_path / "20261128.npz", ids=np.array([1]), vectors=np.array([[1.0, 0.0]], dtype=np.float16))
    with pytest.raises(ev.EncoderMismatchError):
        ev.read_day(str(tmp_path), DAY, ENCODER_A)


def test_ac1_a_killed_write_leaves_no_partial_day_file_and_keeps_the_old_one(tmp_path, monkeypatch):
    ev = _vectors()
    ev.write_day(str(tmp_path), DAY, np.array([1]), np.array([[1.0, 0.0]]), ENCODER_A)
    old = (tmp_path / "20261128.npz").read_bytes()

    def killed(src, dst):
        raise KeyboardInterrupt("killed between the temp write and the rename")
    monkeypatch.setattr(os, "replace", killed)
    with pytest.raises(KeyboardInterrupt):
        ev.write_day(str(tmp_path), DAY, np.array([1, 2]), np.array([[1.0, 0.0], [0.0, 1.0]]), ENCODER_A)
    monkeypatch.undo()
    assert (tmp_path / "20261128.npz").read_bytes() == old
    assert [f for f in _files(tmp_path) if f.endswith(".npz")] == ["20261128.npz"]
    # a day that never completed has no day file at all
    monkeypatch.setattr(os, "replace", killed)
    with pytest.raises(KeyboardInterrupt):
        ev.write_day(str(tmp_path), date(2026, 11, 29), np.array([5]), np.array([[1.0, 0.0]]), ENCODER_A)
    monkeypatch.undo()
    assert "20261129.npz" not in _files(tmp_path)
    assert ev.list_days(str(tmp_path)) == [DAY]


def test_ac2_is_central_is_the_headline_or_lead_rule():
    ec = _central()
    pattern = ec.names_pattern(["Budi Sistuju", "bsj"])
    assert ec.is_central(pattern, "Budi Sistuju diperiksa", "lead tanpa nama")
    assert ec.is_central(pattern, "Judul lain", "BSJ hadir di sidang")
    assert not ec.is_central(pattern, "Judul lain", "lead lain")
    assert not ec.is_central(pattern, "Budisistujuan", "x")              # whole words only
    assert ec.names_pattern([" ", ""]) is None
    body = "Paragraf satu.\n\nParagraf dua.\nParagraf tiga menyebut Budi Sistuju."
    assert ec.lead_of(body) == "Paragraf satu. Paragraf dua."


def test_ac2_entity_pages_imports_the_rule_from_core_entity_central():
    ec = _central()
    path = os.path.join(ROOT, "newscrawler", "web", "entity_pages.py")
    tree = ast.parse(open(path, encoding="utf-8").read())
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "newscrawler.core.entity_central":
            imported |= {a.name for a in node.names}
        if isinstance(node, ast.ImportFrom) and node.module == "newscrawler.core":
            imported |= {a.name for a in node.names if a.name == "entity_central"}
    assert imported, "SYS-259: web/entity_pages.py does not import from newscrawler.core.entity_central"
    defined = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    assert "_names_pattern" not in defined, "SYS-259: entity_pages still defines its own copy of the rule"
    from newscrawler.web import entity_pages
    assert entity_pages._names_pattern is ec.names_pattern


def test_ac2_the_parity_script_exists_and_reads_dev_a():
    path = os.path.join(ROOT, "scripts", "check_entity_central_parity.py")
    assert os.path.exists(path), "SYS-259: scripts/check_entity_central_parity.py does not exist"
    source = open(path, encoding="utf-8").read()
    assert "dev_entities.json" in source or "dev_entities()" in source
    assert "entity_central" in source and "load_rows" in source


def test_ac3_migration_is_registered_and_listed_in_claude_md():
    path = os.path.join(ROOT, "scripts", "migrate.py")
    tree = ast.parse(open(path, encoding="utf-8").read())
    migrations = next(ast.literal_eval(n.value) for n in tree.body
                      if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "MIGRATIONS")
    assert "migrate_entity_timeline.sql" in migrations, "SYS-259: migrate_entity_timeline.sql is not in MIGRATIONS"
    assert os.path.exists(os.path.join(ROOT, "scripts", "migrate_entity_timeline.sql"))
    claude = open(os.path.join(ROOT, "CLAUDE.md"), encoding="utf-8").read()
    assert re.search(r"-f scripts/migrate_entity_timeline\.sql", claude), "SYS-259: CLAUDE.md does not list it"


def test_ac4_the_nightly_runner_starts_the_timeline_job_and_no_model_is_named_in_it():
    runner = open(os.path.join(ROOT, "scripts", "run_scheduled_extraction.py"), encoding="utf-8").read()
    assert "build_timeline.py" in runner, "SYS-259: run_scheduled_extraction.py does not run build_timeline.py"
    script = os.path.join(ROOT, "scripts", "build_timeline.py")
    assert os.path.exists(script), "SYS-259: scripts/build_timeline.py does not exist"
    src = open(script, encoding="utf-8").read() + open(
        os.path.join(ROOT, "newscrawler", "core", "timeline_build.py"), encoding="utf-8").read()
    assert "task='timeline'" in src or 'TASK = "timeline"' in src
    for model_call in ("Summarizer", "ask_json", "increment_api_call_count", "api_usage_log"):
        assert model_call not in src, f"SYS-259: the no-LLM step mentions {model_call}"


def test_b1_nightly_script_runs_timeline_without_a_model_judge(monkeypatch):
    import scripts.build_timeline as bt
    from newscrawler.core import timeline_build

    for_night_called = []
    captured = []

    monkeypatch.setattr(bt, "SQLAlchemyClient", lambda: object())

    def fake_for_night(client):
        for_night_called.append(client)
        return "JUDGE"

    def fake_run(client, day=None, **kwargs):
        captured.append({"day": day, "judge": kwargs.get("judge")})
        return timeline_build.Counts(3, 3, 2)

    monkeypatch.setattr(bt.event_judge, "for_night", fake_for_night)
    monkeypatch.setattr(bt.timeline_build, "run", fake_run)

    assert bt.main(["--day", "2026-12-02"]) == 0
    assert bt.main([]) == 0
    assert for_night_called == [], f"event_judge.for_night was called: {for_night_called}"
    assert [c["judge"] for c in captured] == [None, None]


def test_b1_judge_flag_opts_in_to_pair_judge(monkeypatch):
    import scripts.build_timeline as bt
    from newscrawler.core import timeline_build

    for_night_called = []
    captured = {}
    client_obj = object()

    monkeypatch.setattr(bt, "SQLAlchemyClient", lambda: client_obj)

    def fake_for_night(client):
        for_night_called.append(client)
        return "JUDGE"

    def fake_run(client, day=None, **kwargs):
        captured["day"] = day
        captured["judge"] = kwargs.get("judge")
        return timeline_build.Counts(3, 3, 2, 2, 1, 0.01)

    monkeypatch.setattr(bt.event_judge, "for_night", fake_for_night)
    monkeypatch.setattr(bt.timeline_build, "run", fake_run)

    rc = bt.main(["--day", "2026-12-02", "--judge"])

    assert rc == 0
    assert for_night_called == [client_obj]
    assert captured["judge"] == "JUDGE"

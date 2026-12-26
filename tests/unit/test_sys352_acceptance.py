"""SYS-352 (#726) frozen unit acceptance tests: a resumed build notices a missing or changed canon.npz. Fixtures only,
all files under tmp_path. Frozen at the red commit (.claude/qa-rules.md): never edit; add reproductions only.
"""
from __future__ import annotations

import importlib.util
import json
from datetime import date, timedelta
from pathlib import Path

from newscrawler.core import entity_canon as ec
from newscrawler.core import general_network as gn

BUILDER_PATH = Path(__file__).resolve().parents[2] / "scripts" / "build_general_network.py"
ANCHOR = date(2026, 12, 1)
OUTLETS = ["detik", "kompas", "tempo"]
PARAMS = gn.GraphParams(mega_share=0.12)
TYPES = {10: "PERSON", 11: "PERSON", 12: "ORGANIZATION", 13: "PERSON", 20: "PERSON", 21: "PERSON", 30: "PERSON"}
CANON_A = {10: 10, 11: 10}
CANON_B = {12: 12, 13: 12}


def _builder():
    spec = importlib.util.spec_from_file_location("build_general_network", BUILDER_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _articles():
    out = []
    for sid in range(1, 101):
        if sid <= 6:
            ents = (10, 11, 12)
        elif sid <= 9:
            ents = (12, 13)
        elif sid <= 12:
            ents = (20, 21)
        else:
            ents = (30,)
        out.append(gn.Article(sid, OUTLETS[sid % 3], ents, None, "Berita %d" % sid, ANCHOR - timedelta(days=sid)))
    return out


def _build(out, canon, ckpt=None, resume=False):
    b = _builder()
    out.mkdir(exist_ok=True)
    if canon is None:
        (out / "canon.npz").unlink(missing_ok=True)
    else:
        ec.write_canon(out / "canon.npz", canon)
    return b.build_network(b.InMemorySource(_articles(), ANCHOR), out, TYPES, params=PARAMS, checkpoint_dir=ckpt,
                           checkpoint_days=(60,), resume=resume)


def _snapshot(out, manifest):
    return {p.name: p.read_bytes() for p in out.glob("*.npz")}, manifest["windows"], manifest.get("canon")


def _resumed_equals_fresh(tmp_path, before, after):
    ckpt, out = tmp_path / "ckpt", tmp_path / "out"
    _build(out, before, ckpt)
    resumed = _build(out, after, ckpt, resume=True)
    fresh = _build(tmp_path / "fresh", after)
    got, want = _snapshot(out, resumed), _snapshot(tmp_path / "fresh", fresh)
    if after is None:
        got[0].pop("canon.npz", None)
    assert got == want


class TestAC1CanonAppears:
    def test_checkpoint_without_canon_resumed_with_canon_equals_a_fresh_canon_build(self, tmp_path):
        _resumed_equals_fresh(tmp_path, None, CANON_A)


class TestAC2CanonChanges:
    def test_checkpoint_under_canon_a_resumed_under_b_equals_a_fresh_build_under_b(self, tmp_path):
        _resumed_equals_fresh(tmp_path, CANON_A, CANON_B)

    def test_canon_removed_equals_a_fresh_build_without_canon(self, tmp_path):
        _resumed_equals_fresh(tmp_path, CANON_A, None)

    def test_a_crash_after_pass_one_does_not_revive_the_old_pass_two_checkpoints(self, tmp_path, monkeypatch):
        ckpt, out = tmp_path / "ckpt", tmp_path / "out"
        _build(out, CANON_A, ckpt)

        class Crash(Exception):
            pass

        def crash(*a, **kw):
            raise Crash

        ec.write_canon(out / "canon.npz", CANON_B)
        b = _builder()
        monkeypatch.setattr(b, "finalize_window", crash)
        try:
            b.build_network(b.InMemorySource(_articles(), ANCHOR), out, TYPES, params=PARAMS, checkpoint_dir=ckpt,
                            checkpoint_days=(60,), resume=True)
        except Crash:
            pass
        resumed = _build(out, CANON_B, ckpt, resume=True)
        fresh = _build(tmp_path / "fresh", CANON_B)
        assert _snapshot(out, resumed) == _snapshot(tmp_path / "fresh", fresh)

    def test_an_unchanged_canon_still_reuses_the_checkpoint(self, tmp_path, monkeypatch):
        ckpt, out = tmp_path / "ckpt", tmp_path / "out"
        _build(out, CANON_A, ckpt)
        b = _builder()
        monkeypatch.setattr(b, "pass_one", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("recomputed")))
        b.build_network(b.InMemorySource(_articles(), ANCHOR), out, TYPES, params=PARAMS, checkpoint_dir=ckpt,
                        checkpoint_days=(60,), resume=True)

    def test_a_checkpoint_made_before_the_fix_is_recomputed(self, tmp_path):
        ckpt, out = tmp_path / "ckpt", tmp_path / "out"
        _build(out, CANON_A, ckpt)
        meta = json.loads((ckpt / "pass1.json").read_text())
        meta.pop("canon", None)
        (ckpt / "pass1.json").write_text(json.dumps(meta))
        resumed = _build(out, CANON_B, ckpt, resume=True)
        fresh = _build(tmp_path / "fresh", CANON_B)
        assert _snapshot(out, resumed) == _snapshot(tmp_path / "fresh", fresh)

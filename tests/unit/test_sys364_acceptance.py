"""SYS-364 (#750): checkpoints discard only their own files, survive damage and notice rewritten windows.
Fixtures only, everything under tmp_path."""
from __future__ import annotations

import importlib.util
from datetime import date, timedelta
from pathlib import Path

import pytest

from newscrawler.core import entity_canon as ec
from newscrawler.core import general_network as gn

BUILDER_PATH = Path(__file__).resolve().parents[2] / "scripts" / "build_general_network.py"
ANCHOR = date(2026, 12, 1)
OUTLETS = ["detik", "kompas", "tempo"]
PARAMS = gn.GraphParams(mega_share=0.12)
TYPES = {10: "PERSON", 11: "PERSON", 12: "ORGANIZATION", 13: "PERSON", 20: "PERSON", 21: "PERSON", 30: "PERSON"}
CANON_A = {10: 10, 11: 10}
CANON_B = {12: 12, 13: 12}
NAMES = {i: ["Nama%d" % i] for i in TYPES}
DAYS = (60, 360)


def _builder():
    spec = importlib.util.spec_from_file_location("build_general_network_sys364", BUILDER_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _articles(groups=((10, 11, 12), (12, 13), (20, 21))):
    out = []
    for sid in range(1, 101):
        ents = groups[0] if sid <= 6 else groups[1] if sid <= 9 else groups[2] if sid <= 12 else (30,)
        headline = " dan ".join("Nama%d" % e for e in ents)
        out.append(gn.Article(sid, OUTLETS[sid % 3], ents, None, headline, ANCHOR - timedelta(days=4 * sid)))
    return out


def _build(out, canon=None, ckpt=None, resume=False, names=None, articles=None):
    b = _builder()
    out.mkdir(exist_ok=True)
    if canon is None:
        (out / "canon.npz").unlink(missing_ok=True)
    else:
        ec.write_canon(out / "canon.npz", canon)
    return b.build_network(b.InMemorySource(articles or _articles(), ANCHOR), out, TYPES, params=PARAMS,
                           checkpoint_dir=ckpt, checkpoint_days=DAYS, resume=resume, names=names)


def _snapshot(out, manifest):
    return ({p.name: p.read_bytes() for p in out.glob("*.npz")},
            {k: v for k, v in manifest.items() if k not in ("seconds", "peak_mb")})


@pytest.mark.parametrize("resume", [False, True])
def test_ac1_a_discard_keeps_files_the_build_did_not_write(tmp_path, resume):
    ckpt, out = tmp_path / "ckpt", tmp_path / "out"
    _build(out, CANON_A, ckpt)
    foreign = [ckpt / n for n in ("ckpt_notes.txt", "ckpt_notes.npz", "ckpt_60.npz.bak")]
    for f in foreign:
        f.write_text("mine")
    (ckpt / "ckpt_old").mkdir()
    (ckpt / "ckpt_old" / "keep.txt").write_text("mine")
    manifest = _build(out, CANON_B, ckpt, resume=resume)  # another canon: every checkpoint is discarded
    assert all(f.read_text() == "mine" for f in foreign)
    assert (ckpt / "ckpt_old" / "keep.txt").read_text() == "mine"
    assert _snapshot(out, manifest) == _snapshot(tmp_path / "fresh", _build(tmp_path / "fresh", CANON_B))


def _cut(path, keep):
    data = path.read_bytes()
    path.write_bytes(data[:int(len(data) * keep)])


@pytest.mark.parametrize("names", [None, NAMES])
@pytest.mark.parametrize("damage", [
    ("pass1.json", 0), ("pass1.json", 0.5), ("pass1.npz", 0), ("pass1.npz", 0.1), ("pass1.npz", 0.9),
    ("ckpt_360.npz", 0), ("ckpt_360.npz", 0.5), ("ckpt_360.json", None), ("ckpt_360.json", 0.5),
])
def test_ac2_a_damaged_checkpoint_resumes_to_a_fresh_build(tmp_path, damage, names):
    ckpt, out = tmp_path / "ckpt", tmp_path / "out"
    _build(out, CANON_A, ckpt, names=names)
    name, keep = damage
    if keep is None:
        (ckpt / name).unlink()
    else:
        _cut(ckpt / name, keep)
    resumed = _build(out, CANON_A, ckpt, resume=True, names=names)
    fresh = _build(tmp_path / "fresh", CANON_A, names=names)
    assert _snapshot(out, resumed) == _snapshot(tmp_path / "fresh", fresh)


OTHER = ((10, 20, 30), (13, 21), (11, 12))


@pytest.mark.parametrize("first_names, second_names, canon, articles", [
    (None, None, CANON_B, None),
    (None, None, CANON_A, OTHER),
    (NAMES, NAMES, CANON_A, OTHER),
    (None, NAMES, CANON_A, None),
])
def test_ac3_a_resume_notices_windows_another_run_wrote(tmp_path, first_names, second_names, canon, articles):
    ckpt, out = tmp_path / "ckpt", tmp_path / "out"
    _build(out, CANON_A, ckpt, names=first_names)
    _build(out, canon, names=second_names, articles=articles and _articles(articles))
    resumed = _build(out, CANON_A, ckpt, resume=True, names=first_names)
    fresh = _build(tmp_path / "fresh", CANON_A, names=first_names)
    assert _snapshot(out, resumed) == _snapshot(tmp_path / "fresh", fresh)


@pytest.mark.parametrize("names", [None, NAMES])
def test_guard_an_intact_checkpoint_is_still_reused(tmp_path, monkeypatch, names):
    ckpt, out = tmp_path / "ckpt", tmp_path / "out"
    _build(out, CANON_A, ckpt, names=names)
    b = _builder()
    built = []
    real = b.finalize_window
    monkeypatch.setattr(b, "pass_one", lambda *a, **kw: pytest.fail("pass one recomputed"))
    monkeypatch.setattr(b, "finalize_window", lambda name, *a: built.append(name) or real(name, *a))
    b.build_network(b.InMemorySource(_articles(), ANCHOR), out, TYPES, params=PARAMS, checkpoint_dir=ckpt,
                    checkpoint_days=DAYS, resume=True, names=names)
    assert "1m" not in built and "12m" not in built and built, built

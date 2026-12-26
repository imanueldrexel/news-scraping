"""QA of SYS-352 (#726): what the discard may delete, and resume == fresh after every canon change and crash. Fixtures
only, everything under tmp_path."""
from __future__ import annotations

import importlib.util
import json
from datetime import timedelta
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "qa_sys352_base", Path(__file__).resolve().parents[2] / "unit" / "test_sys352_acceptance.py")
base = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(base)

# Real checkpoint ages (>= RAW_DAYS, as DEFAULT_CHECKPOINT_DAYS) over a 1200-day corpus.
DAYS = (360, 730, 1095)
ARTICLES = [base.gn.Article(a.sitemap_id, a.source, a.entity_ids, None, "Berita %d" % a.sitemap_id,
                           base.ANCHOR - timedelta(days=12 * a.sitemap_id)) for a in base._articles()]
CANONS = {"none": None, "a": base.CANON_A, "b": base.CANON_B}


class Crash(Exception):
    pass


def _run(out, canon, ckpt=None, resume=False, mod=None):
    b = mod or base._builder()
    out.mkdir(exist_ok=True)
    if canon is None:
        (out / "canon.npz").unlink(missing_ok=True)
    else:
        base.ec.write_canon(out / "canon.npz", canon)
    return b.build_network(b.InMemorySource(ARTICLES, base.ANCHOR), out, base.TYPES, params=base.PARAMS,
                           checkpoint_dir=ckpt, checkpoint_days=DAYS, resume=resume)


def _same_as_fresh(tmp_path, out, manifest, canon):
    fresh = _run(tmp_path / "fresh", canon)
    assert base._snapshot(out, manifest) == base._snapshot(tmp_path / "fresh", fresh)


@pytest.mark.parametrize("before", sorted(CANONS))
@pytest.mark.parametrize("after", sorted(CANONS))
@pytest.mark.parametrize("resume", [True, False])
def test_every_canon_transition_equals_fresh(tmp_path, before, after, resume):
    ckpt, out = tmp_path / "ckpt", tmp_path / "out"
    _run(out, CANONS[before], ckpt)
    _same_as_fresh(tmp_path, out, _run(out, CANONS[after], ckpt, resume=resume), CANONS[after])


def _arm(b, monkeypatch, stage, nth):
    """Make the nth call of `stage` raise."""
    seen = [0]

    def wrap(real, match):
        def f(*a, **kw):
            if match(*a):
                seen[0] += 1
                if seen[0] == nth:
                    raise Crash
            return real(*a, **kw)
        return f

    if stage == "pass_one":
        monkeypatch.setattr(b, "pass_one", wrap(b.pass_one, lambda *a: True))
    elif stage == "finalize":
        monkeypatch.setattr(b, "finalize_window", wrap(b.finalize_window, lambda *a: True))
    elif stage == "unlink":
        monkeypatch.setattr(Path, "unlink", wrap(Path.unlink, lambda p, *a: p.name.startswith(("ckpt_", "pass1"))))
    elif stage == "savez":
        monkeypatch.setattr(b.np, "savez", wrap(b.np.savez, lambda p, *a: Path(p).parent.name == "ckpt"))
    elif stage == "write_text":
        monkeypatch.setattr(Path, "write_text", wrap(Path.write_text, lambda p, *a: p.parent.name == "ckpt"))


STAGES = ([("unlink", n) for n in (1, 2, 4, 7)] + [("pass_one", 1)] + [("savez", n) for n in (1, 2, 3, 4)]
          + [("write_text", n) for n in (1, 2, 3, 4)] + [("finalize", n) for n in (1, 2, 5, 14, 28)])


@pytest.mark.parametrize("stage,nth", STAGES)
def test_crash_while_rebuilding_under_a_new_canon_then_resume_equals_fresh(tmp_path, stage, nth):
    ckpt, out = tmp_path / "ckpt", tmp_path / "out"
    _run(out, base.CANON_A, ckpt)
    b = base._builder()
    with pytest.MonkeyPatch.context() as mp:
        _arm(b, mp, stage, nth)
        with pytest.raises(Crash):
            _run(out, base.CANON_B, ckpt, resume=True, mod=b)
    resume = True
    if stage == "write_text" and nth > 1:
        # ckpt_<age>.npz without its .json: --resume raises (as before the fix), a run without it recovers.
        with pytest.raises(FileNotFoundError):
            _run(out, base.CANON_B, ckpt, resume=True)
        resume = False
    _same_as_fresh(tmp_path, out, _run(out, base.CANON_B, ckpt, resume=resume), base.CANON_B)


@pytest.mark.parametrize("damage", ["npz_missing", "json_missing", "npz_truncated_json_missing"])
def test_half_written_pass_one_without_json_is_recomputed(tmp_path, damage):
    ckpt, out = tmp_path / "ckpt", tmp_path / "out"
    _run(out, base.CANON_A, ckpt)
    if damage == "npz_missing":
        (ckpt / "pass1.npz").unlink()
    else:
        (ckpt / "pass1.json").unlink()
        if damage.startswith("npz_truncated"):
            (ckpt / "pass1.npz").write_bytes((ckpt / "pass1.npz").read_bytes()[:40])
    _same_as_fresh(tmp_path, out, _run(out, base.CANON_A, ckpt, resume=True), base.CANON_A)


@pytest.mark.parametrize("keep", [0, 1, 20, -1])
def test_truncated_pass1_json_never_yields_a_wrong_build(tmp_path, keep):
    """A truncated pass1.json raises (as before the fix); the next run without --resume recovers."""
    ckpt, out = tmp_path / "ckpt", tmp_path / "out"
    _run(out, base.CANON_A, ckpt)
    text = (ckpt / "pass1.json").read_text()
    (ckpt / "pass1.json").write_text(text[:keep])
    with pytest.raises(json.JSONDecodeError):
        _run(out, base.CANON_A, ckpt, resume=True)
    _same_as_fresh(tmp_path, out, _run(out, base.CANON_A, ckpt), base.CANON_A)


def _foreign(tmp_path, ckpt, out):
    files = [ckpt / n for n in ("notes.txt", "pass1.json.bak", "model_ckpt_1.bin", "pass2.npz", "sub/ckpt_9.npz")]
    files += [tmp_path / n for n in ("ckpt_outside.npz", "pass1.json")] + [out / "keep.txt"]
    for f in files:
        f.parent.mkdir(exist_ok=True)
        f.write_text("x")
    return files


@pytest.mark.parametrize("resume", [True, False])
def test_discard_leaves_unrelated_outside_and_output_files(tmp_path, resume):
    ckpt, out = tmp_path / "ckpt", tmp_path / "out"
    _run(out, base.CANON_A, ckpt)
    files = _foreign(tmp_path, ckpt, out)
    before = {p.name for p in out.iterdir()}
    _run(out, base.CANON_B, ckpt, resume=resume)
    assert all(f.read_text() == "x" for f in files)
    assert {p.name for p in out.iterdir()} == before


@pytest.mark.parametrize("resume", [True, False])
def test_checkpoint_folder_equal_to_output_keeps_the_map(tmp_path, resume):
    out = tmp_path / "out"
    _run(out, base.CANON_A, out)
    _same_outputs = sorted(p.name for p in out.glob("*.npz") if not p.name.startswith(("ckpt_", "pass1")))
    manifest = _run(out, base.CANON_B, out, resume=resume)
    fresh = _run(tmp_path / "fresh", base.CANON_B)
    for name in _same_outputs:
        assert (out / name).read_bytes() == (tmp_path / "fresh" / name).read_bytes(), name
    assert manifest["windows"] == fresh["windows"]


def test_a_checkpoint_with_no_canon_key_is_not_reused_when_no_canon_is_present(tmp_path):
    """A pre-fix checkpoint may have been written under a canon that has since been removed."""
    ckpt, out = tmp_path / "ckpt", tmp_path / "out"
    _run(out, base.CANON_A, ckpt)
    meta = json.loads((ckpt / "pass1.json").read_text())
    meta.pop("canon")
    (ckpt / "pass1.json").write_text(json.dumps(meta))
    _same_as_fresh(tmp_path, out, _run(out, None, ckpt, resume=True), None)


def test_a_run_without_resume_that_crashes_leaves_no_old_pass_two_checkpoint(tmp_path):
    ckpt, out = tmp_path / "ckpt", tmp_path / "out"
    _run(out, base.CANON_A, ckpt)
    b = base._builder()
    with pytest.MonkeyPatch.context() as mp:
        _arm(b, mp, "finalize", 1)
        with pytest.raises(Crash):
            _run(out, base.CANON_B, ckpt, mod=b)
    _same_as_fresh(tmp_path, out, _run(out, base.CANON_B, ckpt, resume=True), base.CANON_B)

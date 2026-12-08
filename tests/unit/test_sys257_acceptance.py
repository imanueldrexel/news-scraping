"""SYS-257 (#545): a second, disjoint dev draw -- `--seed` and `--exclude-draw` on timeline_r0_draws.py. Pure
`draw` on hand-built entities, and main() against OPS-60's fake database session and tmp paths."""
import json
import os

import pytest

from tests.unit.test_ops60_acceptance import _daily, _entities, _module, _run, _sha, r0  # noqa: F401

OTHER_SEED = 20261201


def _ids(drawn):
    return {e.entity_id for e in drawn.entities}


# ── AC1 ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_ac1_exclude_ids_keeps_every_drawn_entity_and_window_out_and_the_exclusion_file_still_counts():
    mod = _module()
    first = mod.draw(_entities(), _daily(), mod.SEED, set())
    test_entities = {1001, 2002, 3003}
    second = mod.draw(_entities(), _daily(), OTHER_SEED, test_entities, exclude_ids=_ids(first))
    assert len(second.entities) == 30
    assert not _ids(second) & _ids(first), "a drawn entity belongs to the excluded draw"
    assert not _ids(second) & test_entities, "test_entities_excluded.txt is no longer honoured"
    assert not {w.entity_id for w in second.burst_windows} & (_ids(first) | test_entities)
    assert len(second.burst_windows) == 3
    # the default is no exclusion: today's call is unchanged
    assert mod.draw(_entities(), _daily(), mod.SEED, set()) == first


def test_ac1_exclude_draw_reads_the_entity_ids_of_a_draw_file(r0, monkeypatch, tmp_path):  # noqa: F811
    first = tmp_path / "first.json"
    first.write_bytes(r0.to_json(r0.SEED, r0.draw(_entities(), _daily(), r0.SEED, set())).encode())
    first_ids = {e["entity_id"] for e in json.loads(first.read_text(encoding="utf-8"))["entities"]}
    target = tmp_path / "b.json"
    assert _run(r0, monkeypatch, "--seed", str(OTHER_SEED), "--exclude-draw", str(first), "--out", str(target)) == 0
    drawn = json.loads(target.read_text(encoding="utf-8"))
    assert len(drawn["entities"]) == 30 and drawn["seed"] == OTHER_SEED
    assert not {e["entity_id"] for e in drawn["entities"]} & first_ids
    assert not {w["entity_id"] for w in drawn["burst_windows"]} & first_ids


def test_ac1_a_missing_exclude_draw_file_stops_the_run(r0, monkeypatch, tmp_path):  # noqa: F811
    with pytest.raises(SystemExit) as stop:
        _run(r0, monkeypatch, "--exclude-draw", str(tmp_path / "nope.json"), "--out", str(tmp_path / "x.json"))
    assert isinstance(stop.value.code, str) and "nope.json" in stop.value.code, "the run must name the missing file"
    assert not (tmp_path / "x.json").exists()


# ── AC2 ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_ac2_the_same_seed_gives_the_same_draw_and_another_seed_another():
    mod = _module()
    a = mod.draw(_entities(), _daily(), OTHER_SEED, set())
    assert mod.to_json(OTHER_SEED, a) == mod.to_json(OTHER_SEED, mod.draw(_entities(), _daily(), OTHER_SEED, set()))
    assert mod.to_json(OTHER_SEED, a) != mod.to_json(mod.SEED, mod.draw(_entities(), _daily(), mod.SEED, set()))


def test_ac2_no_seed_is_byte_identical_to_todays_and_seed_changes_it(r0, monkeypatch, tmp_path):  # noqa: F811
    assert r0.SEED == 20261124
    plain, same, other = (tmp_path / n for n in ("plain.json", "same.json", "other.json"))
    assert _run(r0, monkeypatch, "--out", str(plain)) == 0
    assert plain.read_bytes() == r0.expected
    assert _run(r0, monkeypatch, "--seed", "20261124", "--out", str(same)) == 0
    assert same.read_bytes() == r0.expected
    assert _run(r0, monkeypatch, "--seed", str(OTHER_SEED), "--out", str(other)) == 0
    assert other.read_bytes() != r0.expected and json.loads(other.read_text(encoding="utf-8"))["seed"] == OTHER_SEED


def test_ac2_an_existing_different_draw_at_out_is_still_refused(r0, monkeypatch, tmp_path, capsys):  # noqa: F811
    target = tmp_path / "draw.json"
    target.write_bytes(r0.expected)
    assert _run(r0, monkeypatch, "--seed", str(OTHER_SEED), "--out", str(target)) == 2
    assert target.read_bytes() == r0.expected
    out = capsys.readouterr()
    assert _sha(r0.expected) in out.out + out.err
    new = r0.to_json(OTHER_SEED, r0.draw(_entities(), _daily(), OTHER_SEED, set())).encode()
    assert _sha(new) in out.out + out.err, "the refusal must print the refused draw's sha256 too"

"""SYS-243 (#525, ADR-036 R0): the seeded dev draw of the entity-timeline research -- 30 entities, 10 per mention
tier, and the 72 h windows around the peak day of 3 top-tier ones, never an excluded (test) entity. Entities and
daily counts are built by hand; no DB."""
import importlib.util
import os
from datetime import date, timedelta

SCRIPT = os.path.join(os.path.dirname(__file__), "..", "..", "scripts", "experiments", "timeline_r0_draws.py")
SEED = 20261124


def _module():
    assert os.path.exists(SCRIPT), "scripts/experiments/timeline_r0_draws.py is not built"
    spec = importlib.util.spec_from_file_location("timeline_r0_draws", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert hasattr(module, "draw"), "timeline_r0_draws has no draw()"
    return module


def _entities():
    """(entity_id, name, mentions): 25 top, 30 mid, 40 tail, the tier edges, and 10 under 20 mentions."""
    rows = [(1000 + i, f"Top {i}", 1000 + 37 * i) for i in range(25)]
    rows += [(2000 + i, f"Mid {i}", 242 + 25 * i) for i in range(30)]
    rows += [(3000 + i, f"Tail {i}", 20 + 5 * i) for i in range(40)]
    rows += [(4000 + i, f"Quiet {i}", 19 - i) for i in range(10)]
    return rows


def _daily():
    """Every top-tier entity's mentions per day: a 60-day flat line with one peak, higher for a higher id."""
    start = date(2026, 9, 25)
    out = {}
    for entity_id, _, _ in _entities():
        if entity_id < 2000:
            days = {start + timedelta(days=d): 5 for d in range(60)}
            days[start + timedelta(days=entity_id % 50)] = entity_id - 900
            out[entity_id] = days
    return out


def _tier(mentions):
    return "top" if mentions >= 1000 else "mid" if mentions >= 242 else "tail" if mentions >= 20 else None


def test_ac1_the_same_30_entities_every_time_ten_per_tier():
    r0 = _module()
    first = r0.draw(_entities(), _daily(), SEED, excluded=set())
    again = r0.draw(list(reversed(_entities())), _daily(), SEED, excluded=set())
    assert first == again
    assert len(first.entities) == 30
    assert len({e.entity_id for e in first.entities}) == 30
    for e in first.entities:
        assert e.tier == _tier(e.mentions), e
    assert sorted(e.tier for e in first.entities) == ["mid"] * 10 + ["tail"] * 10 + ["top"] * 10
    other = r0.draw(_entities(), _daily(), SEED + 1, excluded=set())
    assert {e.entity_id for e in other.entities} != {e.entity_id for e in first.entities}


def test_ac1_tier_edges_are_1000_242_and_20():
    r0 = _module()
    edges = [(1, "A", 1000), (2, "B", 999), (3, "C", 242), (4, "D", 241), (5, "E", 20), (6, "F", 19)]
    filler = [(100 + i, f"T{i}", 5000) for i in range(9)] + [(200 + i, f"M{i}", 500) for i in range(8)]
    filler += [(300 + i, f"L{i}", 100) for i in range(8)]
    daily = {e: {date(2026, 11, 1): 9} for e, _, m in edges + filler if m >= 1000}
    drawn = r0.draw(edges + filler, daily, SEED, excluded=set())
    tiers = {e.entity_id: e.tier for e in drawn.entities}
    assert (tiers.get(1), tiers.get(2), tiers.get(3), tiers.get(4), tiers.get(5)) == ("top", "mid", "mid", "tail",
                                                                                        "tail")
    assert 6 not in tiers


def test_ac1_three_burst_windows_of_72_hours_around_a_top_tier_dev_entitys_peak_day():
    r0 = _module()
    drawn = r0.draw(_entities(), _daily(), SEED, excluded=set())
    top = {e.entity_id for e in drawn.entities if e.tier == "top"}
    assert len(drawn.burst_windows) == 3
    assert len({w.entity_id for w in drawn.burst_windows}) == 3
    peaks = {e: max(days, key=lambda d: (days[d], -d.toordinal())) for e, days in _daily().items()}
    # the three burstiest drawn top-tier entities (the highest peak day)
    expected = sorted(top, key=lambda e: -_daily()[e][peaks[e]])[:3]
    assert sorted(w.entity_id for w in drawn.burst_windows) == sorted(expected)
    for w in drawn.burst_windows:
        assert w.peak_day == peaks[w.entity_id]
        assert w.end - w.start == timedelta(hours=72)
        assert w.start.date() == w.peak_day - timedelta(days=1)
        assert w.start.utcoffset() == timedelta(hours=7)        # WIB days


def test_ac1_an_excluded_entity_is_never_drawn():
    r0 = _module()
    excluded = {1000 + i for i in range(15)} | {2000 + i for i in range(20)} | {3000 + i for i in range(30)}
    drawn = r0.draw(_entities(), _daily(), SEED, excluded=excluded)
    ids = {e.entity_id for e in drawn.entities}
    assert len(ids) == 30 and not ids & excluded
    assert not {w.entity_id for w in drawn.burst_windows} & excluded


def test_ac1_the_exclusion_file_is_read_one_entity_id_per_line(tmp_path):
    r0 = _module()
    assert r0.read_excluded(str(tmp_path / "missing.txt")) == set()
    path = tmp_path / "test_entities_excluded.txt"
    path.write_text("# test entities (gate run)\n1001\n  2002  \n\n3003 Some Name\n", encoding="utf-8")
    assert r0.read_excluded(str(path)) == {1001, 2002, 3003}

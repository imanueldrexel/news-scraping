r"""QA of SYS-270 (#562), round 1: control tests for the pure parts of timeline_r15_mention_moments.py.
All pass at HEAD; they exist so a mutant of each rule goes red. Run: venv\Scripts\python.exe -m pytest tests/qa/qa_20261201/test_qa_sys270.py -q -p no:cacheprovider"""
import os
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts", "experiments"))
import timeline_r15_mention_moments as r15  # noqa: E402

WIB = timezone(timedelta(hours=7))


def _row(sid):
    return SimpleNamespace(sitemap_id=sid, published_at=datetime(2026, 11, 20, 8, tzinfo=WIB))


def _atom(sid, i, day="2026-11-20"):
    return r15.mention_atom(_row(sid), i, {"who": "w", "what": f"x{sid}{i}", "when": day, "quote": f"q{sid}{i}"})


def test_one_mention_of_an_article_per_group():
    atoms = [_atom(1, 0), _atom(1, 1), _atom(2, 0)]
    groups, judged, why = r15.form_groups(atoms, lambda x, y: "same")
    assert why is None
    for g in groups:
        arts = [r15.article_of(a) for a in g]
        assert len(arts) == len(set(arts)), arts
    assert sorted(len(g) for g in groups) == [1, 2]


def test_different_is_a_cannot_link_and_pairs_inside_one_article_are_never_asked():
    asked = []
    atoms = [_atom(1, 0), _atom(1, 1), _atom(2, 0)]

    def judge(x, y):
        asked.append((x, y))
        return "different"
    groups, judged, why = r15.form_groups(atoms, judge)
    assert judged == len(asked) == 2 and sorted(len(g) for g in groups) == [1, 1, 1]


def test_status_split_joined_none():
    a, b, c, d = (_atom(i, 0) for i in (1, 2, 3, 4))
    assert r15.status_of([]) == "no_mentions"
    assert r15.status_of([(a, b, c, d)]) == "joined"
    assert r15.status_of([(a, b), (c, d)]) == "split"
    assert r15.status_of([(a, b, c), (d,)]) == "split"


def test_supported_line_thresholds():
    f = r15.supported_line
    assert f(12, 9, 9, 10, 8) == "SUPPORTED"
    assert f(12, 12, 8, 10, 8) == "INCONCLUSIVE"       # control joined 8 < 9
    assert f(12, 9, 9, 10, 7) == "INCONCLUSIVE"       # pure 0.70 is between 0.60 and 0.80
    assert f(12, 5, 12, 10, 9) == "NOT SUPPORTED"     # mixed split 5 < 6
    assert f(12, 12, 12, 10, 5) == "NOT SUPPORTED"    # pure 0.50 < 0.60
    assert f(12, 6, 12, 10, 6) == "INCONCLUSIVE"      # boundaries: 6/12 and 0.60 are not refuted


def test_mention_day_uses_the_stated_day_else_the_articles():
    row = _row(5)
    assert r15.mention_day(row, {"when": "2026-11-03"}).isoformat() == "2026-11-03"
    assert r15.mention_day(row, {"when": "kemarin"}).isoformat() == "2026-11-20"


def test_parse_any_role_reads_an_out_of_schema_role_and_refuses_an_empty_field():
    ok = '{"mentions": [{"quote": "a", "who": "b", "what": "c", "when": "d", "role": "secondary"}]}'
    assert r15.parse_any_role(ok)[0]["role"] == "secondary"
    assert r15.parse_any_role(ok.replace('"c"', '""')) is None
    assert r15.parse_any_role("nope") is None


def test_a_different_verdict_vetoes_the_later_pair_of_the_merged_groups():
    a, b, c = _atom(1, 0), _atom(2, 0), _atom(3, 0)
    verdicts = {frozenset((a.atom_id, b.atom_id)): "different", frozenset((a.atom_id, c.atom_id)): "same"}
    asked = []

    def judge(x, y):
        asked.append(1)
        return verdicts.get(frozenset((x[0].atom_id, y[0].atom_id)), "same")
    groups, judged, why = r15.form_groups([a, b, c], judge)
    assert judged == 2, "b-c must not be asked: b is cannot-linked to a, which is in c's group"
    assert sorted(len(g) for g in groups) == [1, 2]

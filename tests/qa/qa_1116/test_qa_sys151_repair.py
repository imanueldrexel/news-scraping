"""QA of SYS-151 (#341), AC2: a latar sharing >= 60% of its content words with the previous edition's is
refused. `repair` (SYS-203) re-parses a trimmed answer WITHOUT the previous latar, so a repeat that was first
refused for length comes back accepted as an arc."""
from datetime import date

from tests.unit.newsletter_fakes import FakeNewsroom, arc_answer
from tests.unit.test_newsletter_arcs import ROW, _plan

LATAR = "Kebijakan ini penting bagi pelaku usaha kecil dalam menentukan akses pembiayaan usaha."
PAST = [{"day": date(2026, 9, 28), "stories": [
    {"judul": "Aturan kredit usaha", "terkait_ids": [901], "alur_ids": [], "latar": LATAR, "arc": True}]}]
TAIL = "Pelaku usaha kecil menunggu keputusan " + " ".join(f"biaya{k}" for k in range(80)) + "."


def _edition(monkeypatch, latar):
    s = FakeNewsroom(arc=[lambda p: arc_answer(p, latar=latar)] * 8)
    gen, plan, _ = _plan(monkeypatch, s, hits=[(901, 20260920, 0.80)], rows={901: ROW})
    gen.ds.get_recent_editions.return_value = PAST
    return gen.build_edition(plan, arcs=True)


def test_control_the_repeat_alone_is_refused(monkeypatch):
    e = _edition(monkeypatch, LATAR)
    assert e.arcs["built"] == 0 and e.arcs["refusals"]["repeat"] >= 2


def test_a_repeat_behind_a_too_long_latar_is_not_repaired_into_an_arc(monkeypatch):
    e = _edition(monkeypatch, LATAR + " " + TAIL)
    assert e.arcs["built"] == 0, e.arcs

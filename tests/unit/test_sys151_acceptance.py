"""SYS-151 (#341): story memory for the arcs. A story that was a top story on a recent edition is told as
what changed since: the arc writer reads that edition's date and latar, and a latar that repeats it is refused."""
from datetime import date

from tests.unit.newsletter_fakes import FakeNewsroom, arc_answer
from tests.unit.test_newsletter_arcs import ROW, _plan

LATAR = "Kebijakan ini penting bagi pelaku usaha kecil karena menentukan akses pembiayaan."
PAST = [{"day": date(2026, 9, 28), "stories": [
    {"judul": "Aturan kredit usaha", "terkait_ids": [901], "alur_ids": [], "latar": LATAR, "arc": True}]}]
HITS = [(901, 20260920, 0.80)]


def _gen(monkeypatch, summarizer, past=PAST):
    gen, plan, _ = _plan(monkeypatch, summarizer, hits=HITS, rows={901: ROW})
    gen.ds.get_recent_editions.return_value = past
    return gen, plan


def test_ac1_the_arc_prompt_carries_the_previous_edition_when_the_timeline_matches(monkeypatch):
    s = FakeNewsroom()
    gen, plan = _gen(monkeypatch, s)
    gen.build_edition(plan, arcs=True)
    prompt = s.prompts["arc"][0]
    assert "EDISI SEBELUMNYA" in prompt and LATAR in prompt and "28" in prompt.split("EDISI SEBELUMNYA", 1)[1]
    assert "ceritakan apa yang berubah sejak" in prompt and "jangan ulang latar yang sudah ditulis" in prompt


def test_ac1_no_matching_story_leaves_the_prompt_unchanged(monkeypatch):
    s = FakeNewsroom()
    other = [{"day": date(2026, 9, 28), "stories": [{"judul": "x", "terkait_ids": [555], "alur_ids": [], "latar": LATAR}]}]
    gen, plan = _gen(monkeypatch, s, past=other)
    gen.build_edition(plan, arcs=True)
    assert "EDISI SEBELUMNYA" not in s.prompts["arc"][0]


def test_ac2_a_latar_that_repeats_the_previous_one_is_refused_as_repeat(monkeypatch):
    s = FakeNewsroom(arc=[lambda p: arc_answer(p, latar=LATAR)] * 8)
    gen, plan = _gen(monkeypatch, s)
    edition = gen.build_edition(plan, arcs=True)
    assert edition.arcs["refusals"].get("repeat", 0) >= 2 and edition.arcs["fallback"] >= 1


def test_ac2_a_latar_that_tells_what_changed_passes(monkeypatch):
    changed = "Pemerintah kini menambah plafon pembiayaan, sehingga pelaku usaha kecil punya peluang lain."
    s = FakeNewsroom(arc=[lambda p: arc_answer(p, latar=changed)] * 8)
    gen, plan = _gen(monkeypatch, s)
    edition = gen.build_edition(plan, arcs=True)
    assert edition.arcs["refusals"].get("repeat", 0) == 0


def test_ac3_the_stories_of_the_row_carry_their_latar(monkeypatch):
    s = FakeNewsroom(arc=[lambda p: arc_answer(p, latar="Kebijakan ini penting bagi pelaku usaha kecil.")] * 8)
    gen, plan = _gen(monkeypatch, s, past=[])
    stories = gen.build_edition(plan, arcs=True).stats()["stories"]
    assert stories and all(st.get("latar") == "Kebijakan ini penting bagi pelaku usaha kecil." for st in stories)


# B1 (#475): QA's reproduction
REPAIR_LATAR = "Kebijakan ini penting bagi pelaku usaha kecil dalam menentukan akses pembiayaan usaha."
REPAIR_PAST = [{"day": date(2026, 9, 28), "stories": [
    {"judul": "Aturan kredit usaha", "terkait_ids": [901], "alur_ids": [], "latar": REPAIR_LATAR, "arc": True}]}]
REPAIR_TAIL = "Pelaku usaha kecil menunggu keputusan " + " ".join(f"biaya{k}" for k in range(80)) + "."


def _repair_edition(monkeypatch, latar):
    s = FakeNewsroom(arc=[lambda p: arc_answer(p, latar=latar)] * 8)
    gen, plan, _ = _plan(monkeypatch, s, hits=[(901, 20260920, 0.80)], rows={901: ROW})
    gen.ds.get_recent_editions.return_value = REPAIR_PAST
    return gen.build_edition(plan, arcs=True)


def test_ac2_the_repeat_alone_is_refused_control(monkeypatch):
    e = _repair_edition(monkeypatch, REPAIR_LATAR)
    assert e.arcs["built"] == 0 and e.arcs["refusals"]["repeat"] >= 2


def test_ac2_a_repeat_behind_a_too_long_latar_is_not_repaired_into_an_arc(monkeypatch):
    e = _repair_edition(monkeypatch, REPAIR_LATAR + " " + REPAIR_TAIL)
    assert e.arcs["built"] == 0, e.arcs

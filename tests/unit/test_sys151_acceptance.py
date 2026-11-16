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


# AC1 changed (owner, 2026-11-17): the same-story signal is the past story's whole cluster
def test_ac1_the_prompt_carries_the_previous_edition_when_the_timeline_holds_one_of_its_cluster_ids(monkeypatch):
    s = FakeNewsroom()
    past = [{"day": date(2026, 9, 28), "stories": [
        {"judul": "Aturan kredit usaha", "terkait_ids": [555], "cluster_ids": [555, 901], "alur_ids": [],
         "latar": LATAR, "arc": True}]}]
    gen, plan = _gen(monkeypatch, s, past=past)
    gen.build_edition(plan, arcs=True)
    prompt = s.prompts["arc"][0]
    assert "EDISI SEBELUMNYA" in prompt and LATAR in prompt and "28" in prompt.split("EDISI SEBELUMNYA", 1)[1]
    assert "ceritakan apa yang berubah sejak" in prompt and "jangan ulang latar yang sudah ditulis" in prompt


def test_ac1_a_cluster_without_a_timeline_article_leaves_the_prompt_unchanged(monkeypatch):
    s = FakeNewsroom()
    past = [{"day": date(2026, 9, 28), "stories": [
        {"judul": "x", "terkait_ids": [555], "cluster_ids": [555, 556], "alur_ids": [], "latar": LATAR}]}]
    gen, plan = _gen(monkeypatch, s, past=past)
    gen.build_edition(plan, arcs=True)
    assert "EDISI SEBELUMNYA" not in s.prompts["arc"][0]


def test_ac1_the_stories_of_the_row_carry_their_whole_cluster(monkeypatch):
    gen, plan = _gen(monkeypatch, FakeNewsroom(), past=[])
    clusters = [[a["sitemap_id"] for a in c["articles"]] for section in plan.sections for c in section["clusters"]]
    stories = gen.build_edition(plan, arcs=True).stats()["stories"]
    assert stories
    for story in stories:
        assert story.get("cluster_ids") in clusters and set(story["terkait_ids"]) <= set(story["cluster_ids"])


# AC2 changed (owner, 2026-11-16): one repeated sentence is enough, whatever else the latar adds
NEW_SENTENCE = "Pemerintah kini menambah plafon dan memperpanjang tenor pinjaman bagi koperasi desa di seluruh provinsi."


def test_ac2_one_repeated_sentence_in_a_longer_latar_is_refused_as_repeat(monkeypatch):
    from newscrawler.core import story_words
    latar = LATAR + " " + NEW_SENTENCE
    words, seen = story_words.content_words(latar), story_words.content_words(LATAR)
    assert sum(w in seen for w in words) < 0.6 * len(words)     # the latar as a whole is under the line
    s = FakeNewsroom(arc=[lambda p: arc_answer(p, latar=latar)] * 8)
    gen, plan = _gen(monkeypatch, s)
    edition = gen.build_edition(plan, arcs=True)
    assert edition.arcs["built"] == 0 and edition.arcs["refusals"]["repeat"] >= 2


def test_ac2_a_latar_whose_every_sentence_is_new_passes(monkeypatch):
    latar = NEW_SENTENCE + " Bank penyalur menunggu aturan teknis dari otoritas."
    s = FakeNewsroom(arc=[lambda p: arc_answer(p, latar=latar)] * 8)
    gen, plan = _gen(monkeypatch, s)
    edition = gen.build_edition(plan, arcs=True)
    assert edition.arcs["refusals"].get("repeat", 0) == 0 and edition.arcs["built"] >= 1

"""SYS-406 (#816): acceptance tests -- public-safe editions have no empty leads.

Terms (from the issue): a public-safe build is NUSARADAR_PUBLIC_SAFE on and format v2. A lead is
emptied when after the scrub it has none of inti, what, prose, poin, mengapa_penting,
why_it_matters. A story is eligible when it is summarized and not emptied when told by its plain
summary. Offline: no Postgres, no LLM, no network.
"""
import json
import logging
import re

import pytest

from newscrawler.core import newsletter_copy as copy
from newscrawler.core import newsletter_edition as ne
from newscrawler.core import public_safe
from newscrawler.core.newsletter_html import render_email_html
from newscrawler.core.newsletter_teaser import render_telegram_teaser, render_whatsapp_teaser
from newscrawler.core.story_arc import StoryArc
from tests.unit import test_sys310_acceptance as t310
from tests.unit.newsletter_fakes import FakeNewsroom

IHSG_TITLE = "IHSG anjlok 40,78% sepanjang 2026, OJK perkuat reformasi pasar modal"
BODY = ("inti", "what", "prose", "poin", "mengapa_penting", "why_it_matters")

BI = "BI tahan suku bunga acuan 6,00%"
SBN = "Kemenkeu terbitkan SBN ritel Rp25 triliun"
ADARO = "Adaro ekspansi smelter aluminium Rp12 triliun"
TELKOM = "Telkom tambah kapasitas pusat data 40 MW"
DPR = "DPR sahkan revisi UU BUMN dalam paripurna"
TANGGUL = "Presiden resmikan proyek tanggul laut utara"
FED = "The Fed beri sinyal tahan suku bunga AS"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("NUSARADAR_PUBLIC_SAFE", "1")
    monkeypatch.delenv("NUSARADAR_PRIVATE_PRICES", raising=False)
    monkeypatch.delenv("NUSARADAR_BIND_HOST", raising=False)
    monkeypatch.setenv("NEWSLETTER_FORMAT", "v2")


def _ihsg_wrap():
    return t310._story(IHSG_TITLE, "IHSG anjlok 40,78% sepanjang 2026.", 30, sid=301, slug="ihsg-2026")


def _wrap_sections():
    bench, _ = t310._benchmark_sections()
    bench[0]["clusters"].insert(0, _ihsg_wrap())
    return bench


def _mixed_sections():
    return _wrap_sections() + t310._substantive_sections()


def _only(*juduls):
    """The substantive sections cut down to `juduls`."""
    return [{"topic": s["topic"], "clusters": [c for c in s["clusters"] if c.headline in juduls]}
            for s in t310._substantive_sections()]


def _build(sections, summarizer=None, **kwargs):
    return ne.build(summarizer, sections, t310.D, 40, 10, fmt="v2", **kwargs)


def _bodied(lead) -> bool:
    return any(getattr(lead, key) for key in BODY)


def _ids_by_title(prompt):
    return {m.group(2): int(m.group(1))
            for m in re.finditer(r"^(\d+) \| [^|]+ \| \d+ \| ([^|]+?) \| ", prompt, re.MULTILINE)}


def _editor(utama, duplikat=()):
    """An editor answer naming the top stories by title (read back from the prompt)."""
    def answer(prompt):
        ids = _ids_by_title(prompt)
        picks = [ids[t] for t in utama]
        return json.dumps({"duplikat": [[ids[t] for t in g] for g in duplikat], "hook": "", "stat_of_day": "",
                           "utama": picks,
                           "ringkas_60_detik": [{"id": i, "kalimat": f"Kalimat editor ke-{'abcd'[k]}."}
                                                for k, i in enumerate(picks[:3])]})
    return answer


def _previous(judul, inti):
    return f"## {copy.TOP_STORIES}\n\n### {judul}\n\n{inti}\n"


def _sections_titles(edition):
    return [lead.judul for lead in edition.doc.lead_stories]


# ── AC1 ─────────────────────────────────────────────────────────────────────────────────────

def test_ac1_wraps_stay_out_of_prompt_and_leads_and_become_link_cards():
    newsroom = FakeNewsroom()
    edition = _build(_mixed_sections(), newsroom)
    prompt = newsroom.prompts["editor"][0]
    cands = edition.trace["candidates"]
    wraps = [c for c in cands if public_safe.is_benchmark_wrap(c.story.judul) and c.topic in
             ("markets", "commodities_energy")]
    assert IHSG_TITLE in [c.story.judul for c in wraps]
    titles = [line.split(" | ")[3] for line in prompt.splitlines() if re.match(r"\d+ \| ", line)]
    assert titles and not [t for t in titles if public_safe.is_benchmark_wrap(t)]
    wrap_ids = {c.id for c in wraps}
    assert not wrap_ids & {lead.id for lead in edition.doc.lead_stories}
    assert edition.doc.lead_stories and all(_bodied(lead) for lead in edition.doc.lead_stories)
    cards = {hit.id: hit for hit in edition.doc.quick_hits if hit.id in wrap_ids}
    assert set(cards) == wrap_ids
    for hit in cards.values():
        assert "ringkasan pasar" in hit.text and hit.source_url


def test_ac1_a_clean_title_whose_plain_summary_would_be_scrubbed_away_is_not_a_lead():
    wrapped = "Rupiah melemah 0,42% ke Rp16.250 per dolar AS."
    story = t310._story("Pelaku pasar menanti arah kebijakan", wrapped, 25, sid=302, slug="menanti",
                        sekilas=wrapped)
    sections = [{"topic": "markets", "clusters": [story]}] + t310._substantive_sections()
    newsroom = FakeNewsroom()
    edition = _build(sections, newsroom)
    assert "Pelaku pasar menanti arah kebijakan" not in newsroom.prompts["editor"][0]
    assert "Pelaku pasar menanti arah kebijakan" not in _sections_titles(edition)
    assert all(_bodied(lead) for lead in edition.doc.lead_stories)


# ── AC2 ─────────────────────────────────────────────────────────────────────────────────────

def _arcs_emptying(monkeypatch, *emptied):
    """Arcs on, every arc written; the arcs of the stories titled `emptied` add a figure to the title."""
    calls = []

    def fake_write_arc(summarizer, shown, timeline, digest_date, rejections, previous=None, fmt="v1"):
        judul = shown[0]["headline"]
        calls.append(judul)
        title = f"IHSG naik 2,57%: {judul}" if judul in emptied else f"Alur {judul}"
        return StoryArc(judul=title, hari_ini=f"Narasi {judul}.", latar="", agenda="", sekilas="", terkait=[0],
                        tidak_terkait=[], alur=[])

    monkeypatch.setattr(ne, "write_arc", fake_write_arc)
    inputs = ne.ArcInputs(search=lambda vector, k: [], lookup=lambda ids: {}, centroid=lambda related: [1.0])
    return inputs, calls


def test_ac2_an_emptied_arc_lead_is_replaced_by_the_next_eligible_story(monkeypatch):
    inputs, calls = _arcs_emptying(monkeypatch, ADARO)
    newsroom = FakeNewsroom()
    edition = _build(t310._substantive_sections(), newsroom, arcs=inputs)
    leads = edition.doc.lead_stories
    assert sorted(calls) == sorted([ADARO, BI, TELKOM, DPR])            # no arc call for the replacement
    assert len(newsroom.prompts["editor"]) == 2 and newsroom.calls == 2  # the fallback's editor call and retry
    assert [lead.judul for lead in leads] == [f"Alur {BI}", f"Alur {TELKOM}", f"Alur {DPR}", SBN]
    assert all(_bodied(lead) for lead in leads)
    new = leads[-1]
    assert new.is_arc is False and new.prose == "" and new.what == new.inti != ""
    stories = {c.id: c.story for c in edition.trace["candidates"]}
    sentences = edition.doc.sixty_seconds
    assert len(sentences) == ne.POLICY_ARCS.sixty_min
    assert stories[edition.trace["choice"].utama[0]].sekilas in sentences
    assert not [s for s in sentences if "Adaro" in s]
    assert stories[leads[2].id].sekilas in sentences                     # refilled
    assert [s["judul"] for s in edition.stories] == [lead.judul for lead in leads]
    assert edition.utama == 4


def test_ac2_the_replacement_honours_the_duplicate_groups(monkeypatch):
    inputs, _ = _arcs_emptying(monkeypatch, ADARO)
    newsroom = FakeNewsroom(editor=[_editor([ADARO, BI, DPR], duplikat=[[BI, SBN]])])
    edition = _build(t310._substantive_sections(), newsroom, arcs=inputs)
    assert _sections_titles(edition) == [f"Alur {BI}", f"Alur {DPR}", TELKOM]


def test_ac2_the_replacement_honours_the_section_quota(monkeypatch):
    sections = t310._substantive_sections()
    sections[1]["clusters"].insert(1, t310._story(
        "Pertamina tambah armada kapal tanker", "Pertamina menambah armada kapal tanker.", 11, sid=303,
        slug="tanker"))
    inputs, _ = _arcs_emptying(monkeypatch, BI)
    newsroom = FakeNewsroom(editor=[_editor([ADARO, "Pertamina tambah armada kapal tanker", BI, DPR])])
    edition = _build(sections, newsroom, arcs=inputs)
    assert _sections_titles(edition)[-1] == SBN                          # Telkom is a third corporate story


def test_ac2_the_replacement_honours_the_previous_edition(monkeypatch):
    inputs, _ = _arcs_emptying(monkeypatch, ADARO)
    newsroom = FakeNewsroom(editor=[_editor([ADARO, BI, DPR])])
    previous = _previous(TELKOM, "Telkom memperluas pusat data sebesar 40 MW tahun ini.")
    edition = _build(t310._substantive_sections(), newsroom, arcs=inputs, previous=previous)
    assert _sections_titles(edition) == [f"Alur {BI}", f"Alur {DPR}", SBN]


def test_ac2_with_no_other_eligible_story_the_lead_keeps_its_plain_summary(monkeypatch):
    inputs, _ = _arcs_emptying(monkeypatch, ADARO)
    edition = _build(_only(ADARO, BI, DPR), FakeNewsroom(), arcs=inputs)
    assert _sections_titles(edition) == [f"Alur {BI}", f"Alur {DPR}", ADARO]
    assert all(_bodied(lead) for lead in edition.doc.lead_stories)
    assert len(edition.doc.sixty_seconds) == 3


# ── AC3 ─────────────────────────────────────────────────────────────────────────────────────

def test_ac3_a_repeated_lead_is_filled_by_an_eligible_story_never_a_wrap():
    newsroom = FakeNewsroom(editor=[_editor([BI, SBN, ADARO, TELKOM, DPR, TANGGUL])])
    previous = _previous(DPR, "DPR menyetujui revisi UU BUMN bersama pemerintah.")
    edition = _build(_mixed_sections(), newsroom, previous=previous)
    titles = _sections_titles(edition)
    assert edition.editor_fallback is False
    assert titles == [BI, SBN, ADARO, TELKOM, TANGGUL, FED]
    assert all(_bodied(lead) for lead in edition.doc.lead_stories)


# ── AC4 ─────────────────────────────────────────────────────────────────────────────────────

def test_ac4_too_few_eligible_stories_means_fewer_leads_none_emptied():
    edition = _build(_wrap_sections() + _only(ADARO, DPR), FakeNewsroom())
    assert sorted(_sections_titles(edition)) == sorted([ADARO, DPR])
    assert all(_bodied(lead) for lead in edition.doc.lead_stories)


@pytest.mark.parametrize("arcs_on", [False, True], ids=["summaries", "arcs"])
def test_ac4_an_all_wraps_day_is_still_built_without_leads_or_an_editor_call(monkeypatch, caplog, tmp_path,
                                                                             arcs_on):
    from tests.unit.test_sys348_acceptance import _make_client
    inputs, calls = _arcs_emptying(monkeypatch)
    newsroom = FakeNewsroom()
    caplog.set_level(logging.INFO)
    edition = _build(_wrap_sections(), newsroom, arcs=inputs if arcs_on else None)
    assert edition is not None
    doc = edition.doc
    assert doc.lead_stories == [] and doc.sixty_seconds == [] and edition.utama == 0
    assert newsroom.calls == 0 and calls == []
    assert edition.editor_fallback is False and doc.editor_fallback is False
    assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 1
    assert doc.quick_hits and all("ringkasan pasar" in hit.text and hit.source_url for hit in doc.quick_hits)
    assert render_email_html(doc) and render_telegram_teaser(doc) and render_whatsapp_teaser(doc)
    digests = tmp_path / "digests"
    digests.mkdir()
    (digests / f"{t310.D.isoformat()}-edition.json").write_text(json.dumps(doc.to_dict()), encoding="utf-8")
    assert _make_client(monkeypatch, digests).get(f"/edisi/{t310.D.isoformat()}").status_code == 200


# ── AC5 ─────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("public,fmt", [("0", "v2"), ("1", "v1")], ids=["private", "v1"])
def test_ac5_private_mode_and_v1_still_offer_wraps_to_the_editor(monkeypatch, public, fmt):
    monkeypatch.setenv("NUSARADAR_PUBLIC_SAFE", public)
    newsroom = FakeNewsroom()
    sections = [{"topic": "markets", "clusters": [_ihsg_wrap()]}] + t310._substantive_sections()
    edition = ne.build(newsroom, sections, t310.D, 40, 10, fmt=fmt)
    assert IHSG_TITLE in newsroom.prompts["editor"][0]
    assert edition is not None

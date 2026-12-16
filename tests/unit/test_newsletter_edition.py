"""SYS-83 (#240): the 5-minute edition -- one editor call picks 6-8 top stories
under the owner's quotas and writes the 60-second block; anything the rules
refuse is asked again once, then a deterministic portal-count pick takes over;
duplicates collapse; the word budget trims Sekilas only; the full digest is
unchanged and the edition is a second file."""
import json
import os
from datetime import date
from unittest.mock import MagicMock

import pytest

import newscrawler.core.newsletter_edition as ne
import newscrawler.core.newsletter_generator as ng
from newscrawler.core.story_summary import StorySummary
from newscrawler.core.summarizer import QuotaExhausted, SummarizerError
from tests.unit.newsletter_fakes import FakeNewsroom

D = date(2026, 10, 4)


def _cluster(name, portals, summarized=True):
    story = StorySummary(f"Judul {name}", f"Inti {name} senilai Rp2.574.000.", [f"Poin {name}."], "",
                         f"Sekilas {name}.", [0], []) if summarized else None
    return ng.Story(summary=story, outlets=[f"S{k}" for k in range(portals)], headline=f"Portal {name}",
                    links=[{"source": "KONTAN", "link": f"http://x/{name}", "headline": name}],
                    source_text=f"{name} Rp 2.574.000 pada 2026", articles=[])


def _sections(spec):
    """spec: [(topic, [(name, portals), ...]), ...] in SECTION_ORDER."""
    return [{"topic": topic, "clusters": [_cluster(n, p) if not isinstance(p, tuple) else _cluster(n, *p)
                                          for n, p in clusters]}
            for topic, clusters in spec]


# ids: m1=1 m2=2 m3=3 | p1=4 p2=5 | c1=6 | g1=7 g2=8 | l1=9 l2=10 | i1=11
# (m4 is 4th in Pasar and not among the day's 6 largest: no candidate)
DAY = [("markets", [("m1", 11), ("m2", 6), ("m3", 4), ("m4", 1)]),
       ("macro_policy", [("p1", 8), ("p2", 3)]),
       ("corporate", [("c1", 5)]),
       ("politics_government", [("g1", 7), ("g2", 2)]),
       ("tech_science", [("l1", 4), ("l2", 3)]),
       ("international", [("i1", 2)])]


@pytest.fixture
def cands():
    return ne.candidates(_sections(DAY))


def _editor(utama=(1, 4, 7, 2, 9, 6), sixty=None, duplikat=()):
    # (no digits in the default sentences: the number guard would rightly refuse an id written into one)
    sixty = sixty if sixty is not None else [{"id": i, "kalimat": "Kalimat tentang berita ini."} for i in utama[:3]]
    return json.dumps({"duplikat": [list(g) for g in duplikat], "utama": list(utama), "ringkas_60_detik": sixty})


class TestCandidates:
    def test_at_most_three_per_section_numbered_in_order(self, cands):
        assert [(c.id, c.cluster.headline) for c in cands][:4] == \
            [(1, "Portal m1"), (2, "Portal m2"), (3, "Portal m3"), (4, "Portal p1")]
        assert len(cands) == 11 and "Portal m4" not in [c.cluster.headline for c in cands]

    def test_a_small_third_story_is_a_candidate_and_a_fourth_is_not(self):
        """DBT-57 (#252): in DAY the 3rd Pasar story is also one of the day's 6 largest, so it would stay a
        candidate as "guaranteed" whatever the per-section count. Here neither c (3rd) nor d (4th) is."""
        cands = ne.candidates(_sections([("markets", [("a", 20), ("b", 19), ("c", 2), ("d", 1)]),
                                         ("macro_policy", [("e", 18), ("f", 17)]),
                                         ("corporate", [("g", 16), ("h", 15)])]))
        names = [c.cluster.headline for c in cands]
        assert names == ["Portal a", "Portal b", "Portal c", "Portal e", "Portal f", "Portal g", "Portal h"]
        assert not cands[2].guaranteed

    def test_the_prompt_lists_summarized_candidates_with_section_portals_and_inti(self, cands):
        cands[0].cluster.summary = None
        prompt = ne.build_prompt(cands, D)
        assert "10 kandidat berita Minggu, 4 Oktober 2026" in prompt
        assert "4 | Kebijakan & Makroekonomi | 8 | Judul p1 | Inti p1 senilai Rp2.574.000." in prompt
        assert "| Judul m1 |" not in prompt
        # replay 2026-10-05: with "one sentence per top story" read literally, 3 of 3 first answers had 8
        assert "3-5 kalimat SAJA (bukan satu kalimat untuk setiap berita utama)" in prompt


class TestParseEditor:
    def test_a_valid_answer(self, cands):
        choice = ne.parse_editor(_editor(), cands)
        assert choice.utama == [1, 4, 7, 2, 9, 6]
        assert [i for i, _ in choice.sixty] == [1, 4, 7]

    @pytest.mark.parametrize("answer,reason", [
        ("bukan json", "json"),
        (_editor(utama=(1, 4, 7, 2, 9, 99)), "json"),                       # an id that is not a candidate
        (_editor(utama=(1, 4, 7, 2, 9)), "rules"),                          # 5 top stories
        (_editor(utama=(1, 2, 4, 5, 6, 7, 9, 10, 8)), "rules"),             # 9 top stories
        (_editor(utama=(1, 2, 3, 4, 7, 9)), "rules"),                       # 3 from Pasar
        (_editor(utama=(1, 2, 4, 5, 6, 7)), "rules"),                       # 1 non-finance, 2 were available
        (_editor(utama=(1, 4, 7, 2, 9, 6), duplikat=[(1, 2)]), "rules"),    # one event twice
        (_editor(utama=(1, 4, 7, 2, 9, 9)), "rules"),                       # an id twice
        (_editor(sixty=[{"id": 1, "kalimat": "a."}, {"id": 4, "kalimat": "b."}]), "rules"),       # 2 sentences
        (_editor(sixty=[{"id": 1, "kalimat": "a."}, {"id": 1, "kalimat": "b."}, {"id": 4, "kalimat": "c."}]),
         "rules"),                                                           # two about one story
        (_editor(sixty=[{"id": 1, "kalimat": "a."}, {"id": 4, "kalimat": "b."}, {"id": 3, "kalimat": "c."}]),
         "rules"),                                                           # about a non-top story
        (_editor(sixty=[{"id": 1, "kalimat": " ".join(["kata"] * 19)}, {"id": 4, "kalimat": "b."},
                        {"id": 7, "kalimat": "c."}]), "length"),
        (_editor(sixty=[{"id": 1, "kalimat": "Laba Rp9.999."}, {"id": 4, "kalimat": "b."},
                        {"id": 7, "kalimat": "c."}]), "number"),
        (_editor(sixty=[{"id": 1}, {"id": 4, "kalimat": "b."}, {"id": 7, "kalimat": "c."}]), "json"),
    ])
    def test_each_rule(self, cands, answer, reason):
        with pytest.raises(ne.Rejected) as e:
            ne.parse_editor(answer, cands)
        assert e.value.reason == reason

    def test_more_than_five_sentences_keep_the_first_five_whole(self, cands):
        """Replays 2026-10-05: 6 of 6 first answers had one sentence per top story (8)."""
        sixty = [{"id": i, "kalimat": "Kalimat tentang berita ini."} for i in (1, 4, 7, 2, 9, 6)]
        choice = ne.parse_editor(_editor(sixty=sixty), cands)
        assert [i for i, _ in choice.sixty] == [1, 4, 7, 2, 9] and choice.sixty_trimmed == 1

    def test_a_trimmed_sentence_is_not_checked_but_a_kept_one_is(self, cands):
        bad_first = [{"id": 1, "kalimat": "Laba Rp9.999."}] + [{"id": i, "kalimat": "a."} for i in (4, 7, 2, 9, 6)]
        with pytest.raises(ne.Rejected):
            ne.parse_editor(_editor(sixty=bad_first), cands)
        bad_sixth = [{"id": i, "kalimat": "a."} for i in (1, 4, 7, 2, 9)] + [{"id": 6, "kalimat": "Laba Rp9.999."}]
        assert ne.parse_editor(_editor(sixty=bad_sixth), cands).sixty_trimmed == 1

    def test_a_number_from_that_storys_articles_passes(self, cands):
        sixty = [{"id": 1, "kalimat": "Emas Rp2.574.000 pada 2026."}, {"id": 4, "kalimat": "b."},
                 {"id": 7, "kalimat": "c."}]
        assert ne.parse_editor(_editor(sixty=sixty), cands).sixty[0][1] == "Emas Rp2.574.000 pada 2026."

    def test_overlapping_duplicate_groups_are_one_event(self, cands):
        choice = ne.parse_editor(_editor(duplikat=[(3, 5), (5, 8)]), cands)
        assert choice.groups == [{3, 5, 8}]

    def test_a_small_day_needs_fewer_top_stories(self):
        cands = ne.candidates(_sections([("markets", [("m1", 5), ("m2", 4)]), ("tech_science", [("l1", 3), ("l2", 3)])]))
        choice = ne.parse_editor(_editor(utama=(1, 3, 2, 4)), cands)          # capacity is 4: 2 per section
        assert choice.utama == [1, 3, 2, 4]

    def test_no_non_finance_quota_when_none_reached_three_portals(self):
        cands = ne.candidates(_sections([("markets", [("m1", 9), ("m2", 8)]), ("macro_policy", [("p1", 7), ("p2", 6)]),
                                         ("corporate", [("c1", 5), ("c2", 4)]), ("law_crime", [("l1", 2)])]))
        assert ne.parse_editor(_editor(utama=(1, 2, 3, 4, 5, 6)), cands).utama == [1, 2, 3, 4, 5, 6]


class _Editor:
    name = "editor"

    def __init__(self, *answers):
        self.answers, self.prompts = list(answers), []

    def summarize(self, prompt):
        self.prompts.append(prompt)
        item = self.answers.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class TestChoose:
    def test_valid_on_the_first_try(self, cands):
        choice, fallback, reasons = ne.choose(_Editor(_editor()), cands, D)
        assert (choice.utama, fallback, reasons) == ([1, 4, 7, 2, 9, 6], False, [])

    def test_a_refusal_is_asked_again_with_its_reason(self, cands):
        e = _Editor(_editor(utama=(1, 2, 3, 4, 7, 9)), _editor())
        choice, fallback, reasons = ne.choose(e, cands, D)
        assert (fallback, reasons) == (False, ["rules"])
        assert "Jawaban sebelumnya ditolak: lebih dari 2 berita utama dari rubrik Pasar" in e.prompts[1]

    def test_two_refusals_fall_back(self, cands):
        choice, fallback, reasons = ne.choose(_Editor("x", "y"), cands, D)
        assert (fallback, reasons) == (True, ["json", "json"])
        assert choice.utama == ne.deterministic(cands).utama

    def test_a_quota_falls_back_without_a_retry(self, cands):
        e = _Editor(QuotaExhausted("429"))
        assert ne.choose(e, cands, D)[1:] == (True, ["quota"]) and len(e.prompts) == 1

    def test_a_failed_call_is_retried(self, cands):
        choice, fallback, reasons = ne.choose(_Editor(SummarizerError("timeout"), _editor()), cands, D)
        assert (fallback, reasons) == (False, ["error"])

    def test_no_provider_is_the_fallback_without_a_call(self, cands):
        assert ne.choose(None, cands, D)[1:] == (True, ["no_provider"])


class TestDeterministic:
    def test_by_portal_count_under_the_quotas(self, cands):
        choice = ne.deterministic(cands)
        # 2 non-finance reserved (g1 7, l1 4), then finance by portals; Pasar capped at 2 (m3 is out)
        assert choice.utama == [1, 4, 7, 2, 6, 9]
        assert [i for i, _ in choice.sixty] == [1, 4, 7, 2]
        assert choice.sixty[0][1] == "Sekilas m1."

    def test_finance_first_when_no_non_finance_reached_three_portals(self):
        cands = ne.candidates(_sections([("markets", [("m1", 9), ("m2", 2)]), ("macro_policy", [("p1", 2)]),
                                         ("corporate", [("c1", 2)]), ("politics_government", [("g1", 2), ("g2", 2)]),
                                         ("law_crime", [("l1", 2)])]))
        utama = ne.deterministic(cands).utama
        # every finance story is taken before any non-finance one; ties keep their rank order
        assert utama == [1, 2, 3, 4, 5, 6] and 7 not in utama

    def test_one_story_per_duplicate_group(self, cands):
        assert 2 not in ne.deterministic(cands, groups=[{1, 2}]).utama


class TestRenderAndBudget:
    def test_the_edition(self, cands):
        choice = ne.Choice([1, 4, 7, 2, 9, 6], [(1, "Satu."), (4, "Dua."), (7, "Tiga.")])
        md, words, sekilas = ne.render(cands, choice, D, 1798, 24, 90)
        assert md.index("## Hari Ini dalam 60 Detik") < md.index("## Berita Utama") < md.index("## Sekilas")
        assert "- Satu.\n- Dua.\n- Tiga." in md
        assert md.count("### ") == 6
        assert "### [Judul m1](http://x/m1)\n\nInti m1 senilai Rp2.574.000.\n\n- Poin m1." in md
        assert "**Diberitakan 11 portal** · [Baca di Kontan →](http://x/m1)" in md
        assert [s.line for s in sekilas] == ["- **Pasar ·** Sekilas m3.", "- **Makro ·** Sekilas p2.",
                                             "- **Politik ·** Sekilas g2.", "- **Teknologi ·** Sekilas l2.",
                                             "- **Internasional ·** Sekilas i1."]
        assert [s.id for s in sekilas] == [3, 5, 8, 10, 11]
        assert "Disarikan dari 1.798 artikel di 24 portal." in md and "Edisi lengkap memuat 90 berita." in md
        assert words == ne.reader_words(md)

    def test_a_duplicate_of_a_top_story_is_not_in_sekilas_and_a_group_shows_once(self, cands):
        choice = ne.Choice([1, 4, 7, 2, 9, 6], [(1, "Satu."), (4, "Dua."), (7, "Tiga.")], [{1, 3}, {8, 11}])
        lines = [s.line for s in ne.render(cands, choice, D, 10, 3, 11)[2]]
        assert not any("m3" in l for l in lines)
        assert any("g2" in l for l in lines) and not any("i1" in l for l in lines)

    def test_a_story_without_a_summary_stays_in_the_archive_and_the_edition_says_so(self):
        cands = ne.candidates(_sections([("markets", [("m1", 5), ("m2", (4, False)), ("m3", 3)])]))
        md, _, sekilas = ne.render(cands, ne.Choice([1], [(1, "Satu.")]), D, 10, 3, 3)
        assert sekilas == [ne.SekilasLine("- **Pasar ·** Sekilas m3.", 3, guaranteed=True)]   # 3 stories: all top 6
        assert "Portal m2" not in md
        assert "> Sebagian ringkasan tidak tersedia hari ini; 1 berita hanya ada di edisi lengkap." in md

    def test_no_notice_when_every_candidate_has_a_summary(self, cands):
        md = ne.render(cands, ne.Choice([1, 4, 7, 2, 9, 6], [(1, "Satu.")]), D, 10, 3, 11)[0]
        assert "Sebagian ringkasan" not in md

    def test_the_word_budget_drops_sekilas_from_the_bottom_never_a_top_story(self, cands, monkeypatch):
        choice = ne.Choice([1, 4, 7, 2, 9, 6], [(1, "Satu."), (4, "Dua."), (7, "Tiga.")])
        full_md, full_words, full = ne.render(cands, choice, D, 10, 3, 11)
        monkeypatch.setattr(ne, "WORD_BUDGET", full_words - 4)
        md, words, kept = ne.render(cands, choice, D, 10, 3, 11)
        assert words <= ne.WORD_BUDGET and kept == full[:len(kept)] and len(kept) < len(full)
        assert md.count("### ") == 6

    def test_over_budget_keeps_the_top_stories_and_the_days_largest(self, cands, monkeypatch):
        """CTO decision 2026-10-05: a Sekilas line of one of the day's 6 largest stories is never trimmed."""
        monkeypatch.setattr(ne, "WORD_BUDGET", 10)
        md, words, kept = ne.render(cands, ne.Choice([1, 4, 7, 2, 9, 6], [(1, "a.")]), D, 10, 3, 11)
        assert md.count("### ") == 6
        assert [s.id for s in kept] == [3] and kept[0].guaranteed      # m3 (4 portals) is among the 6 largest

    def test_reader_words_skip_link_targets_and_separators(self):
        assert ne.reader_words("### [Judul satu](http://a.b/c-d-e)\n**Diberitakan 3 portal** · [Baca →](http://x)") == 6

    def test_the_budget_is_the_tickets_1200_words(self):
        """DBT-57 (#252): the trimming tests patch the budget; this pins SYS-83's number."""
        assert ne.WORD_BUDGET == 1200

    def test_a_judul_with_square_brackets_keeps_its_title_a_link(self):
        """DBT-57 (#252): "[" or "]" in a judul would end the markdown link label early."""
        sections = _sections([("markets", [("m1", 5)])])
        sections[0]["clusters"][0].summary = StorySummary("Saham [PACK] naik 133,88%", "Inti.", [], "", "S.", [0], [])
        md = ne.render(ne.candidates(sections), ne.Choice([1], [(1, "Satu.")]), D, 10, 3, 1)[0]
        assert "### [Saham (PACK) naik 133,88%](http://x/m1)" in md


class TestTheDaysLargestStories:
    """CTO/owner decision 2026-10-05: the day's 6 largest stories are always candidates and, when
    not a top story, always get a Sekilas line. 2026-09-28: the IHSG close (14 portals) was 4th in
    Pasar behind three 18-19-portal stories and never reached the editor."""

    CROWDED = [("markets", [("emas", 19), ("rupiah", 19), ("bei", 18), ("ihsg", 14), ("goto", 7)]),
               ("macro_policy", [("bi", 15), ("halal", 8), ("bpjs", 8), ("wamenkeu", 7)]),
               ("law_crime", [("kpk", 6), ("lapas", 5), ("tawuran", 3)])]

    def test_a_large_story_ranked_low_in_its_section_is_a_candidate(self):
        cands = ne.candidates(_sections(self.CROWDED))
        names = [(c.cluster.headline, c.guaranteed) for c in cands]
        assert ("Portal ihsg", True) in names                       # 4th in Pasar, 14 portals: one of the 6 largest
        assert not [n for n, _ in names if n in ("Portal goto", "Portal wamenkeu")]   # 5th / 4th, not in the 6
        assert sum(c.guaranteed for c in cands) == 6

    def test_it_gets_a_sekilas_line_past_the_per_section_cap(self):
        cands = ne.candidates(_sections(self.CROWDED))
        ids = {c.cluster.headline: c.id for c in cands}
        choice = ne.Choice([ids["Portal bi"], ids["Portal kpk"]], [(ids["Portal bi"], "a.")])
        lines = [s.line for s in ne.render(cands, choice, D, 10, 3, 12)[2]]
        assert [l for l in lines if l.startswith("- **Pasar")] == [
            "- **Pasar ·** Sekilas emas.", "- **Pasar ·** Sekilas rupiah.", "- **Pasar ·** Sekilas bei.",
            "- **Pasar ·** Sekilas ihsg."]                           # 4 lines: the cap is 3, ihsg is guaranteed

    def test_the_budget_trims_other_lines_first(self, monkeypatch):
        cands = ne.candidates(_sections(self.CROWDED))
        ids = {c.cluster.headline: c.id for c in cands}
        choice = ne.Choice([ids["Portal bi"], ids["Portal kpk"]], [(ids["Portal bi"], "a.")])
        full = ne.render(cands, choice, D, 10, 3, 12)
        monkeypatch.setattr(ne, "WORD_BUDGET", full[1] - 4)
        kept = ne.render(cands, choice, D, 10, 3, 12)[2]
        dropped = {s.id for s in full[2]} - {s.id for s in kept}
        assert dropped and not any(s.guaranteed for s in full[2] if s.id in dropped)


def _story_cand(cid, topic, judul, text, portals=5):
    cluster = _cluster(str(cid), portals)
    cluster.summary = StorySummary(judul, text, [], "", text, [0], [])
    return ne.Candidate(cid, topic, cluster)


class TestEchoGuard:
    """CTO/owner decision 2026-10-05: a Sekilas line that repeats a top story is hidden.
    2026-09-28 showed the Trump/Iran proposal as a top story and again in Sekilas."""

    TRUMP = _story_cand(1, "international", "Trump tolak proposal damai Iran, harga minyak dunia naik",
                        "Presiden AS Donald Trump menolak proposal damai Iran; harga minyak naik.")

    @pytest.mark.parametrize("judul,sekilas,hidden", [
        ("Iran tegaskan jalur diplomasi", "Iran tegaskan diplomasi, Trump tolak proposal damai dan prediksi perundingan.",
         True),
        ("Netanyahu kunjungi UEA", "Netanyahu dilaporkan berkunjung diam-diam ke Abu Dhabi.", False),
        ("Harga emas dunia naik tipis", "Harga emas dunia naik tipis pagi ini.", False),   # 3 shared, no name
    ])
    def test_pairs(self, judul, sekilas, hidden):
        assert ne.echoes(_story_cand(2, "international", judul, sekilas), self.TRUMP) is hidden

    def test_four_shared_words_need_no_name(self):
        """v5 replay, 2026-10-03: "Komdigi" opens every sentence, so it is not seen as a name."""
        top = _story_cand(1, "tech_science", "Komdigi: banyak paket internet belum penuhi aturan kuota tak hangus",
                          "Komdigi menilai banyak paket internet belum penuhi putusan MK soal sisa kuota tak hangus.")
        repeat = _story_cand(2, "macro_policy", "Komdigi larang biaya tambahan untuk perlindungan sisa kuota",
                             "Komdigi larang operator pungut biaya perlindungan sisa kuota internet.")
        other = _story_cand(3, "tech_science", "Komdigi dan BSSN usut jual beli data pribadi ilegal",
                            "Komdigi dan BSSN usut jual beli data pribadi.")
        assert ne.echoes(repeat, top) and not ne.echoes(other, top)

    def test_two_cases_of_one_institution_are_not_echoes(self):
        """SYS-67's KPK pair: one name in common is not enough."""
        a = _story_cand(1, "law_crime", "KPK periksa Bobby Rizaldi soal BPK Muara Enim", "KPK memeriksa Bobby Rizaldi.")
        b = _story_cand(2, "law_crime", "KPK beber setoran uang haram ke Kanwil BPN Jatim", "KPK membeberkan setoran.")
        assert not ne.echoes(b, a)

    def test_sentence_openers_are_not_names(self):
        words = ne.content_words("Pemerintah salurkan bantuan. Harga naik di Jakarta, kata KPK.")
        assert words["pemerintah"] is False and words["harga"] is False
        assert words["jakarta"] is True and words["kpk"] is True and "di" not in words

    # SYS-86 (#246): QA's pairs. Each top story is a v5 replay's judul + inti verbatim; each Sekilas line is a
    # distinct event of the same day. The first rule hid all four.
    DISTINCT = [
        (("Prabowo perintahkan audit forensik keuangan haji BPKH",
          "Presiden Prabowo Subianto memerintahkan audit forensik tata kelola keuangan haji yang dikelola BPKH, "
          "menurut Wamenhaj Dahnil Anzar Simanjuntak."),
         ("Presiden Prabowo berhentikan sementara Wagub Babel Hellyana",
          "Presiden Prabowo Subianto memberhentikan sementara Wagub Bangka Belitung Hellyana.")),
        (("Pemerintah salurkan BSU Rp900.000 ke 13,3 juta pekerja",
          "Pemerintah menyalurkan Bantuan Subsidi Upah Rp900.000 per pekerja untuk periode Oktober-Desember 2026 "
          "dengan anggaran Rp12 triliun."),
         ("Penjualan rumah subsidi turun, pengembang minta bantuan pemerintah",
          "Penjualan rumah subsidi anjlok, pengembang minta bantuan pemerintah.")),
        (("LPS bayar klaim simpanan Rp243,02 miliar nasabah empat BPR Jabar",
          "LPS membayarkan Rp243,02 miliar klaim penjaminan simpanan nasabah empat BPR/BPRS di Jawa Barat yang "
          "izin usahanya dicabut."),
         ("Proyek data center AI Jatiluhur dihentikan sementara karena izin belum rampung",
          "Gubernur Jawa Barat hentikan proyek data center di Jatiluhur karena izin belum lengkap.")),
        (("Proyek data center AI Rp3,5 triliun di Jatiluhur disetop",
          "Gubernur Jawa Barat Dedi Mulyadi menghentikan sementara proyek data center AI BDx Data Centers senilai "
          "Rp3,5 triliun di Jatiluhur, Purwakarta."),
         ("EJIF 2026 hasilkan komitmen investasi Rp2,4 triliun di Jatim",
          "EJIF 2026 di Jawa Timur hasilkan komitmen investasi senilai Rp2,4 triliun.")),
    ]

    @pytest.mark.parametrize("top,other", DISTINCT, ids=["prabowo", "subsidi", "jawa-barat", "jawa-timur"])
    def test_one_person_or_place_in_common_is_not_a_repeat(self, top, other):
        assert not ne.echoes(_story_cand(2, "x", *other), _story_cand(1, "x", *top))

    def test_the_true_repeats_are_still_hidden(self):
        """2026-09-28's Trump/Iran pair and 2026-10-03's Komdigi sisa-kuota pair, as QA wrote them."""
        trump = _story_cand(1, "international", "Trump tolak proposal damai Iran, harga minyak dunia naik",
                            "Presiden AS Donald Trump menolak proposal damai Iran sehingga harga minyak dunia naik.")
        assert ne.echoes(_story_cand(2, "international", "Iran tegaskan diplomasi, Trump tolak proposal damai",
                                     "Trump menolak proposal damai Iran meski Teheran tegaskan jalur diplomasi."), trump)

    def test_a_word_capitalised_in_one_text_only_is_not_a_shared_name(self):
        """"Bantuan Subsidi Upah" is a programme's name; "rumah subsidi" is not. Counted as a name, subsidi
        plus two plain words (pemerintah, pekerja) would hide the housing story under the BSU one."""
        top = _story_cand(1, "x", "Bantuan Subsidi Upah cair",
                          "Pemerintah mencairkan Bantuan Subsidi Upah bagi pekerja.")
        other = _story_cand(2, "x", "Penjualan rumah subsidi turun",
                            "Pengembang minta pemerintah tambah kuota rumah subsidi bagi pekerja.")
        assert not ne.echoes(other, top)

    def test_a_name_opening_a_sentence_is_still_not_an_event_word(self):
        """Replay 2026-10-05, 2026-10-01 (untuned): the Wamenkeu inauguration was hidden under the Kapolri one --
        "Prabowo" opens the Sekilas line, so it counted as a shared event word next to "melantik"."""
        top = _story_cand(1, "x", "Suyudi Ario Seto dilantik jadi Kapolri gantikan Listyo Sigit",
                          "Presiden Prabowo melantik Suyudi Ario Seto sebagai Kapolri dan Wahyu Hadiningrat sebagai "
                          "Wakapolri di Istana Negara, Kamis (1/10/2026).")
        other = _story_cand(2, "x", "Prabowo lantik Luky Alfirman dan Nurkholisoh Ibnu Aman sebagai Wamenkeu",
                            "Prabowo melantik dua Wamenkeu baru di Istana pada Kamis (1/10/2026).")
        assert not ne.echoes(other, top)

    def test_a_title_case_judul_does_not_hide_a_repeat(self):
        """Replay 2026-10-05, 2026-09-25: the model wrote this judul in Title Case, so every word read as a name and
        the walk-out shown twice shared no event word."""
        top = _story_cand(1, "x", "Delegasi Indonesia walk out saat Netanyahu berpidato di PBB",
                          "Delegasi Indonesia meninggalkan aula Sidang Majelis Umum PBB Ke-81 saat PM Israel Benjamin "
                          "Netanyahu berpidato, Kamis (24/9/2026).")
        other = _story_cand(2, "x", "Netanyahu Pidato di PBB, Puluhan Delegasi Walk Out",
                            "Netanyahu berpidato di PBB, puluhan delegasi walk out sebagai protes.")
        assert ne.echoes(other, top)

    def test_a_shared_name_needs_two_shared_event_words(self):
        top = _story_cand(1, "x", "KPK periksa Bobby Rizaldi", "KPK memeriksa Bobby Rizaldi soal suap.")
        one = _story_cand(2, "x", "KPK geledah kantor BPN Jatim", "KPK menggeledah kantor BPN soal suap.")
        two = _story_cand(3, "x", "KPK periksa saksi suap BPN", "KPK periksa saksi suap BPN Jatim.")
        assert not ne.echoes(one, top)            # KPK + suap: one event word
        assert ne.echoes(two, top)                # KPK + periksa, suap

    def test_an_echo_is_hidden_counted_and_its_story_still_counts_as_shown(self):
        cands = [self.TRUMP, _story_cand(2, "international", "Iran tegaskan jalur diplomasi",
                                         "Iran tegaskan diplomasi, Trump tolak proposal damai."),
                 _story_cand(3, "international", "Netanyahu kunjungi UEA", "Netanyahu berkunjung ke Abu Dhabi.")]
        lines, echoed = ne._sekilas(cands, ne.Choice([1], [(1, "a.")]))
        assert [s.id for s in lines] == [3] and echoed == [2]


class TestBuildAndBriefing:
    def test_nothing_summarized_is_no_edition(self):
        assert ne.build(None, _sections([("markets", [("m1", (5, False))])]), D, 1, 1) is None

    def test_the_briefing_reads_the_message_back_from_the_file(self, cands):
        md = ne.render(cands, ne.Choice([1, 4, 7, 2, 9, 6], [(1, "Satu."), (4, "Dua."), (7, "Tiga.")]),
                       D, 10, 3, 11)[0]
        assert ne.briefing(md) == (["Satu.", "Dua.", "Tiga."], 6)

    def test_the_edition_path(self):
        assert ne.edition_path(os.path.join("digests", "2026-10-04.md")) == os.path.join("digests",
                                                                                          "2026-10-04-ringkas.md")


# ── In the generator ────────────────────────────────────────────────────────

def _a(i, topic, cluster, source):
    return {"sitemap_id": i, "headline": f"Berita {i}", "source": source, "category": "news", "link": f"http://x/{i}",
            "posted_at": 20261004, "topic": topic, "l1_text": f"isi {i}", "_cluster": cluster}


ARTS = [_a(10 * c + k, topic, c, src)
        for c, topic in enumerate(["markets", "markets", "tech_science", "politics_government"])
        for k, src in enumerate(["KONTAN", "DETIK", "KOMPAS"])]


def _generate(monkeypatch, tmp_path, summarizer):
    ds = MagicMock()
    gen = ng.NewsletterGenerator(ds, summarizer=summarizer, embed_documents=lambda t: [[0.0]] * len(t))
    monkeypatch.setattr(ng, "NEWSLETTER_MIN_CLUSTER_SIZE", 2)
    monkeypatch.setattr(ng, "DIGESTS_DIR", str(tmp_path))
    monkeypatch.setattr(gen, "_cluster", lambda vectors: [int(v[0]) for v in vectors])
    monkeypatch.setattr(gen, "_merge_across_sections", lambda entries, vectors: entries)
    monkeypatch.setattr(gen, "_encode", lambda texts: [[a["_cluster"]] for a in ARTS])
    ds.get_articles_for_date.return_value = ARTS
    return gen.generate(D), ds


class TestInTheGenerator:
    def test_both_files_and_the_row(self, monkeypatch, tmp_path):
        path, ds = _generate(monkeypatch, tmp_path, FakeNewsroom())
        assert path.edition == str(tmp_path / "2026-10-04-ringkas.md") and os.path.exists(path.edition)
        digest = open(path, encoding="utf-8").read()
        assert digest.count("### ") == 4                           # the archive still holds every shown story
        stats = ds.save_digest.call_args.kwargs["categories"][ng.EDITION_KEY]
        assert stats["built"] and stats["utama"] == 4 and stats["editor_fallback"] is True
        assert stats["editor_rejections"] == ["json", "json"] and stats["words"] <= ne.WORD_BUDGET
        assert ds.save_digest.call_args.kwargs["file_path"] == str(path)

    def test_the_editor_is_one_call_after_the_summaries(self, monkeypatch, tmp_path):
        s = FakeNewsroom(editor=[_editor(utama=(1, 3, 2, 4))])
        path, ds = _generate(monkeypatch, tmp_path, s)
        assert len(s.prompts["editor"]) == 1 and len(s.prompts["story"]) == 4
        assert ds.save_digest.call_args.kwargs["categories"][ng.EDITION_KEY]["editor_fallback"] is False

    def test_an_edition_that_fails_costs_nothing_but_itself(self, monkeypatch, tmp_path):
        stale = tmp_path / "2026-10-04-ringkas.md"
        stale.write_text("yesterday's run", encoding="utf-8")
        monkeypatch.setattr(ne, "build", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
        path, ds = _generate(monkeypatch, tmp_path, FakeNewsroom())
        assert open(path, encoding="utf-8").read().count("### ") == 4
        assert path.edition is None and not stale.exists()
        assert "5-minute edition not built: RuntimeError: boom" in path.note
        assert ds.save_digest.call_args.kwargs["categories"][ng.EDITION_KEY] == {"built": False,
                                                                                 "reason": "RuntimeError: boom"}

    def test_once_the_calls_stopped_the_editor_is_not_asked(self, monkeypatch, tmp_path):
        s = FakeNewsroom(story=[lambda p: FakeNewsroom().summarize(p), QuotaExhausted("429")])
        path, ds = _generate(monkeypatch, tmp_path, s)
        assert s.prompts["editor"] == []
        assert ds.save_digest.call_args.kwargs["categories"][ng.EDITION_KEY]["editor_rejections"] == ["quota"]


class TestSys310FormatAndRegressions:
    @staticmethod
    def _bench_story(judul, inti, portals, *, posted_at=20261216, slug="bench"):
        summary = StorySummary(judul, inti, [], "", inti, [0], [])
        art = {
            "sitemap_id": abs(hash(slug)) % 100000,
            "source": "KONTAN",
            "headline": judul,
            "link": f"http://x/{slug}",
            "posted_at": posted_at,
            "l1_text": f"{judul}. {inti}",
        }
        return ng.Story(
            summary=summary,
            outlets=[f"S{k}" for k in range(portals)],
            headline=judul,
            links=[{"source": "KONTAN", "link": f"http://x/{slug}", "headline": judul}],
            source_text=f"{judul}. {inti}",
            articles=[art],
            related=[art],
        )

    def test_v1_with_benchmarks_stays_byte_compatible_and_populates_doc(self, monkeypatch):
        day = date(2026, 12, 16)
        ihsg = self._bench_story("IHSG ditutup menguat 0,85% ke level 7.320,45",
                                 "IHSG ditutup menguat 0,85% ke level 7.320,45.", 18, slug="ihsg")
        rupiah = self._bench_story("Rupiah melemah 0,42% ke Rp16.250 per dolar AS",
                                   "Rupiah melemah 0,42% ke Rp16.250 per dolar AS.", 17, slug="rupiah")
        sections = [
            {"topic": "markets", "clusters": [ihsg, rupiah]},
            {"topic": "macro_policy", "clusters": [_cluster("bi", 10), _cluster("sbn", 8)]},
            {"topic": "corporate", "clusters": [_cluster("adro", 12), _cluster("tlkm", 9)]},
            {"topic": "politics_government", "clusters": [_cluster("dpr", 9)]},
            {"topic": "international", "clusters": [_cluster("fed", 8)]},
        ]

        monkeypatch.setenv("NEWSLETTER_FORMAT", "v1")
        ed_v1 = ne.build(None, sections, day, 50, 10)
        assert ed_v1 is not None
        assert "## Papan Pasar" not in ed_v1.markdown
        assert "IHSG ditutup menguat 0,85%" in ed_v1.markdown
        assert "Rupiah melemah 0,42%" in ed_v1.markdown
        assert [t.symbol for t in ed_v1.doc.market_strip] == ["IHSG", "USD/IDR"]

        cands = ed_v1.trace["candidates"]
        expected_v1 = ne._markdown(
            {c.id: c for c in cands},
            ed_v1.trace["choice"],
            ed_v1.trace["kept"],
            ed_v1.unsummarized,
            day,
            50,
            10,
            sum(len(s["clusters"]) for s in sections),
        )
        assert ed_v1.markdown.encode("utf-8") == expected_v1.encode("utf-8")

        monkeypatch.setenv("NEWSLETTER_FORMAT", "v2")
        ed_v2 = ne.build(None, sections, day, 50, 10)
        assert ed_v2 is not None
        assert "## Papan Pasar" in ed_v2.markdown
        by_id = {c.id: c for c in ed_v2.trace["candidates"]}
        v2_utama = [by_id[cid].cluster for cid in ed_v2.trace["choice"].utama]
        assert ihsg not in v2_utama and rupiah not in v2_utama

    def test_superseded_stale_benchmark_dropped_while_unreplaced_stale_kept(self):
        from newscrawler.core.market_strip import drop_superseded_stale_benchmarks

        day = date(2026, 12, 16)
        brent_stale = self._bench_story(
            "Harga minyak Brent melonjak 2,50% ke US$81,10 per barel",
            "Harga minyak mentah Brent melonjak 2,50% ke US$81,10 per barel pada Selasa (15/12).",
            19,
            posted_at=20261215,
            slug="brent-stale",
        )
        brent_today = self._bench_story(
            "Harga minyak Brent turun 1,20% ke US$78,40 per barel",
            "Harga minyak mentah Brent turun 1,20% ke US$78,40 per barel pada Rabu (16/12).",
            11,
            posted_at=20261216,
            slug="brent-today",
        )
        emas_stale_only = self._bench_story(
            "Harga emas Antam turun Rp10.000 ke Rp1.500.000 per gram",
            "Harga emas batangan Antam turun Rp10.000 ke Rp1.500.000 per gram pada Selasa (15/12).",
            14,
            posted_at=20261215,
            slug="emas-stale",
        )
        cands = [
            ne.Candidate(1, "commodities_energy", brent_stale),
            ne.Candidate(2, "commodities_energy", brent_today),
            ne.Candidate(3, "commodities_energy", emas_stale_only),
        ]
        kept = drop_superseded_stale_benchmarks(cands, day)
        assert [c.cluster for c in kept] == [brent_today, emas_stale_only]

    def test_write_edition_handles_legacy_edition_without_doc_attr(self, tmp_path):
        from types import SimpleNamespace

        class LegacyEdition(SimpleNamespace):
            words, utama, sekilas, editor_fallback = 10, 1, 0, False

            def stats(self):
                return {"built": True}

        gen = ng.NewsletterGenerator.__new__(ng.NewsletterGenerator)
        gen.ds = MagicMock()
        gen.build_edition = lambda plan, **kwargs: LegacyEdition(markdown="# Rangkuman\n\nIsi.\n", trace={})
        stats, path, ed = gen._write_edition(SimpleNamespace(date=D), str(tmp_path / "2026-10-04.md"))
        assert stats == {"built": True}
        assert path == str(tmp_path / "2026-10-04-ringkas.md")
        assert os.path.exists(path)
        assert not os.path.exists(tmp_path / "2026-10-04-edition.json")
        assert not hasattr(ed, "doc")

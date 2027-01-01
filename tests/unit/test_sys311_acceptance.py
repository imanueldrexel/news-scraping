"""SYS-311 (#666): Morning Brew + Smart Brevity editorial voice & multi-source attribution."""
import json
from datetime import date, timedelta
from unittest.mock import MagicMock

import pytest

import newscrawler.core.constants as constants
import newscrawler.core.newsletter_copy as copy
import newscrawler.core.newsletter_edition as ne
import newscrawler.core.newsletter_generator as ng
import newscrawler.core.story_arc as sa
from newscrawler.core.llm_json import Rejected
from newscrawler.core.newsletter_schema import EditionDoc, from_json
from newscrawler.core.story_summary import StorySummary
from newscrawler.core.thread_finder import TimelineItem

D = date(2026, 12, 16)
D_INT = 20261216


def _article(sid: int, source: str, headline: str, text: str, slug: str, posted_at: int = D_INT) -> dict:
    return {
        "sitemap_id": sid,
        "source": source,
        "headline": headline,
        "link": f"https://{source.lower()}.example/{slug}-{sid}",
        "posted_at": posted_at,
        "l1_text": text,
    }


def _multi_source_story(
    judul: str,
    inti: str,
    why: str,
    portals: int,
    *,
    sid_base: int,
    slug: str,
    sources_spec=("DETIK", "BISNIS", "KONTAN", "INVESTORID"),
    unrelated_source: str = "TRIBUN",
) -> ng.Story:
    related = [
        _article(
            sid_base + idx,
            src,
            f"{judul} ({src})",
            f"{judul}. {inti} {why}",
            f"{slug}-{src.lower()}",
        )
        for idx, src in enumerate(sources_spec)
    ]
    unrelated = _article(
        sid_base + 99,
        unrelated_source,
        f"Berita lain tidak terkait {slug}",
        "Topik yang sama sekali berbeda tanpa kaitan dengan peristiwa utama.",
        f"unrelated-{slug}",
    )
    all_articles = related + [unrelated]
    summary = StorySummary(
        judul=judul,
        inti=inti,
        poin=[f"Fakta utama dari {judul}."],
        mengapa_penting=why,
        sekilas=inti,
        terkait=list(range(len(related))),
        tidak_terkait=[len(related)],
    )
    source_text = "\n\n".join(f"{a['headline']}\n{a['l1_text']}" for a in related)
    return ng.Story(
        summary=summary,
        outlets=[f"S{k}" for k in range(portals)],
        headline=judul,
        links=[{"source": a["source"], "link": a["link"], "headline": a["headline"]} for a in related],
        source_text=source_text,
        articles=all_articles,
        related=related,
    )


def _fixture_sections():
    return [
        {
            "topic": "macro_policy",
            "clusters": [
                _multi_source_story(
                    "BI tahan suku bunga acuan 6,00%",
                    "Bank Indonesia mempertahankan BI Rate di level 6,00% pada Rabu (16/12).",
                    "Keputusan BI menjaga stabilitas nilai tukar dan biaya kredit perbankan.",
                    14,
                    sid_base=100,
                    slug="bi-rate",
                    sources_spec=("DETIK", "BISNIS", "KONTAN", "INVESTORID"),
                ),
                _multi_source_story(
                    "Kemenkeu terbitkan SBN ritel Rp25 triliun",
                    "Kemenkeu menawarkan SBN ritel senilai Rp25 triliun bagi investor domestik.",
                    "Penerbitan SBN memperdalam basis pembiayaan APBN dari pasar lokal.",
                    9,
                    sid_base=200,
                    slug="sbn-ritel",
                    sources_spec=("TEMPO", "KOMPAS", "KONTAN"),
                ),
            ],
        },
        {
            "topic": "corporate",
            "clusters": [
                _multi_source_story(
                    "Adaro ekspansi smelter aluminium Rp12 triliun",
                    "Adaro menganggarkan Rp12 triliun untuk pembangunan smelter aluminium baru.",
                    "Ekspansi ini memperluas hilirisasi mineral dan diversifikasi pendapatan emiten.",
                    12,
                    sid_base=300,
                    slug="adaro-smelter",
                    sources_spec=("DETIK", "INVESTORID", "BISNIS"),
                ),
                _multi_source_story(
                    "Telkom tambah kapasitas pusat data 40 MW",
                    "Telkom memperluas kapasitas pusat data sebesar 40 MW untuk layanan cloud.",
                    "Penambahan kapasitas menopang pertumbuhan permintaan komputasi AI domestik.",
                    8,
                    sid_base=400,
                    slug="telkom-dc",
                    sources_spec=("KOMPAS", "KONTAN"),
                ),
            ],
        },
        {
            "topic": "politics_government",
            "clusters": [
                _multi_source_story(
                    "DPR sahkan revisi UU BUMN dalam paripurna",
                    "DPR menyetujui revisi UU BUMN bersama pemerintah pada rapat paripurna.",
                    "Aturan baru mengubah tata kelola dan pengawasan perusahaan pelat merah.",
                    11,
                    sid_base=500,
                    slug="uu-bumn",
                    sources_spec=("ANTARANEWS", "KOMPAS", "TEMPO"),
                ),
            ],
        },
        {
            "topic": "tech_science",
            "clusters": [
                _multi_source_story(
                    "Komdigi atur registrasi kartu SIM biometrik",
                    "Komdigi menerbitkan aturan registrasi kartu SIM berbasis biometrik bagi operator.",
                    "Kebijakan ini ditujukan menekan penipuan digital dan penyalahgunaan nomor seluler.",
                    10,
                    sid_base=600,
                    slug="sim-biometrik",
                    sources_spec=("DETIK", "KOMPAS", "BISNIS"),
                ),
            ],
        },
        {
            "topic": "international",
            "clusters": [
                _multi_source_story(
                    "The Fed beri sinyal tahan suku bunga AS",
                    "Pejabat The Fed mengisyaratkan suku bunga acuan AS tetap stabil akhir tahun ini.",
                    "Sikap The Fed meredam tekanan arus keluar modal dari pasar negara berkembang.",
                    7,
                    sid_base=700,
                    slug="the-fed",
                    sources_spec=("TEMPO", "BISNIS", "KONTAN"),
                ),
            ],
        },
    ]


def _make_day_plan(day: date = D) -> ng.DayPlan:
    sections = _fixture_sections()
    articles = [a for s in sections for c in s["clusters"] for a in c.articles]
    return ng.DayPlan(date=day, articles=articles, vectors=[], sections=sections, stats=ng.SummaryStats())


class _StubbedV2Summarizer:
    """Deterministic stub returning valid v2 editor JSON and v2 story_arc JSON."""

    def __init__(self, *, editor_payload: dict = None, arc_payloads: list = None):
        self.editor_payload = editor_payload
        self.arc_payloads = list(arc_payloads or [])
        self.calls = []

    def summarize(self, prompt: str) -> str:
        self.calls.append(prompt)
        if "KANDIDAT" in prompt:
            payload = self.editor_payload or {
                "duplikat": [],
                "hook": "BI menahan suku bunga sementara korporasi dan regulator bergerak cepat hari ini.",
                "stat_of_day": "BI menahan suku bunga acuan di level 6,00% pada Rabu (16/12).",
                "utama": [1, 3, 5, 6, 2, 4],
                "ringkas_60_detik": [
                    {"id": 1, "kalimat": "Bank Indonesia menahan suku bunga acuan di level 6,00%."},
                    {"id": 3, "kalimat": "Adaro menganggarkan Rp12 triliun untuk ekspansi smelter aluminium."},
                    {"id": 5, "kalimat": "DPR mengesahkan revisi UU BUMN dalam rapat paripurna."},
                    {"id": 6, "kalimat": "Komdigi menerbitkan aturan registrasi kartu SIM berbasis biometrik."},
                ],
            }
            return json.dumps(payload, ensure_ascii=False)
        if self.arc_payloads:
            return json.dumps(self.arc_payloads.pop(0), ensure_ascii=False)
        raise AssertionError("Unexpected LLM call in _StubbedV2Summarizer")


class TestAC1SmartBrevityAndMultiSource:
    def test_ac1_v2_build_populates_what_why_and_multi_outlet_terkait_sources(self, monkeypatch):
        monkeypatch.setenv("NEWSLETTER_FORMAT", "v2")
        plan = _make_day_plan()
        summarizer = _StubbedV2Summarizer()

        edition = ne.build(
            summarizer,
            plan.sections,
            plan.date,
            len(plan.articles),
            len({a["source"] for a in plan.articles}),
        )
        assert edition is not None
        assert isinstance(edition.doc, EditionDoc)
        assert edition.doc.format == "v2"
        assert edition.doc.hook.strip()
        assert "6,00%" in edition.doc.stat_of_day
        assert edition.doc == from_json(edition.doc.to_json())

        # Every LeadStory has non-empty what, source-grounded why_it_matters, and 2-3 multi-outlet sources from terkait
        assert len(edition.doc.lead_stories) == 6
        for lead in edition.doc.lead_stories:
            assert lead.what.strip(), f"LeadStory {lead.judul!r} missing `what`"
            assert lead.why_it_matters.strip(), f"LeadStory {lead.judul!r} missing `why_it_matters`"
            assert 2 <= len(lead.sources) <= 3, f"Expected 2-3 sources, got {len(lead.sources)} for {lead.judul!r}"
            # Distinct outlets (multi-outlet attribution)
            outlets = [s.outlet for s in lead.sources]
            assert len(set(outlets)) == len(outlets)
            # Never includes the tidak_terkait CNBC article
            assert all("unrelated-" not in s.url for s in lead.sources)

        # BI Rate story had terkait outlets (DETIK, BISNIS, KONTAN, INVESTORID) -> top 3 by SOURCE_AUTHORITY
        bi_lead = next(s for s in edition.doc.lead_stories if "BI tahan" in s.judul)
        assert [s.outlet for s in bi_lead.sources] == ["Bisnis.com", "Kontan", "Investor.id"]

    def test_ac1_v2_with_arcs_uses_prompt_v2_and_parse_v2(self, monkeypatch):
        monkeypatch.setenv("NEWSLETTER_FORMAT", "v2")
        plan = _make_day_plan()
        editor_payload = {
            "duplikat": [],
            "hook": "Suku bunga ditahan dan hilirisasi jalan terus di tengah pekan ini.",
            "stat_of_day": "BI mempertahankan suku bunga acuan di level 6,00%.",
            "utama": [1, 3, 5],
            "ringkas_60_detik": [
                {"id": 1, "kalimat": "Bank Indonesia menahan suku bunga acuan di level 6,00%."},
                {"id": 3, "kalimat": "Adaro menganggarkan Rp12 triliun untuk ekspansi smelter aluminium."},
                {"id": 5, "kalimat": "DPR mengesahkan revisi UU BUMN dalam rapat paripurna."},
            ],
        }
        arc_payloads = [
            {
                "sebab": [],
                "judul": "BI tahan suku bunga acuan di 6,00%",
                "what": "Bank Indonesia mempertahankan BI Rate di level 6,00% pada Rabu (16/12).",
                "why_it_matters": "Keputusan BI menjaga stabilitas nilai tukar dan biaya kredit perbankan.",
                "timeline": "",
                "watch_next": "",
                "sekilas": "BI mempertahankan suku bunga acuan di 6,00%.",
                "terkait": [0, 1, 2, 3],
                "tidak_terkait": [4],
                "alur": [],
            },
            {
                "sebab": [],
                "judul": "Adaro siapkan Rp12 triliun untuk smelter aluminium",
                "what": "Adaro menganggarkan Rp12 triliun untuk pembangunan smelter aluminium baru.",
                "why_it_matters": "Ekspansi ini memperluas hilirisasi mineral dan diversifikasi pendapatan emiten.",
                "timeline": "",
                "watch_next": "",
                "sekilas": "Adaro menganggarkan Rp12 triliun untuk smelter aluminium baru.",
                "terkait": [0, 1, 2],
                "tidak_terkait": [3],
                "alur": [],
            },
            {
                "sebab": [],
                "judul": "DPR sahkan revisi UU BUMN dalam paripurna",
                "what": "DPR menyetujui revisi UU BUMN bersama pemerintah pada rapat paripurna.",
                "why_it_matters": "Aturan baru mengubah tata kelola dan pengawasan perusahaan pelat merah.",
                "timeline": "",
                "watch_next": "",
                "sekilas": "DPR mengesahkan revisi UU BUMN bersama pemerintah.",
                "terkait": [0, 1, 2],
                "tidak_terkait": [3],
                "alur": [],
            },
        ]
        summarizer = _StubbedV2Summarizer(editor_payload=editor_payload, arc_payloads=arc_payloads)
        arc_inputs = ne.ArcInputs(
            search=lambda vec, k: [],
            lookup=lambda ids: {},
            centroid=lambda arts: [1.0, 0.0],
        )

        edition = ne.build(
            summarizer,
            plan.sections,
            plan.date,
            len(plan.articles),
            len({a["source"] for a in plan.articles}),
            arcs=arc_inputs,
        )
        assert edition is not None
        assert edition.arcs["built"] == 3
        assert edition.doc is not None
        assert len(edition.doc.lead_stories) == 3
        for lead in edition.doc.lead_stories:
            assert lead.is_arc is True
            assert lead.what.strip()
            assert lead.why_it_matters.strip()
            assert 2 <= len(lead.sources) <= 3

    def test_ac1_parse_v2_enforces_source_causal_and_sys309_guards(self):
        digest_date = date(2026, 12, 11)
        shown = [
            "BRI Siap Salurkan KUR Perumahan Rp1 Triliun\n"
            "BRI bakal menyalurkan KUR Perumahan Rp1 triliun ke 4.265 nasabah yang dijadwalkan 23 Desember 2026. "
            "Direktur Utama menyebut langkah ini karena permintaan rumah subsidi meningkat. "
            "MPR menyetujui Amran/Sugiono dalam rapat sebelumnya, namun Amran memimpin koordinasi program.",
            "BRI Siapkan Penyaluran KUR Perumahan\n"
            "BRI menyiapkan penyaluran KUR Perumahan Rp1 triliun bagi 4.265 nasabah, dijadwalkan pada 23 Desember 2026. "
            "Amran Sulaiman mendukung program perumahan rakyat tersebut.",
        ]

        def _v2_json(**override):
            data = {
                "sebab": [],
                "judul": "BRI siapkan KUR Perumahan Rp1 triliun bagi 4.265 nasabah",
                "what": "BRI bakal menyalurkan KUR Perumahan Rp1 triliun bagi 4.265 nasabah pada 23 Desember 2026.",
                "why_it_matters": "Program ini memperluas akses pembiayaan bagi 4.265 nasabah perumahan.",
                "timeline": "",
                "watch_next": "Penyaluran dijadwalkan berlangsung pada 23 Desember 2026.",
                "sekilas": "BRI bakal salurkan KUR Perumahan Rp1 triliun pada 23 Desember 2026.",
                "terkait": [0, 1],
                "tidak_terkait": [],
                "alur": [],
            }
            data.update(override)
            return json.dumps(data, ensure_ascii=False)

        # Clean grounded v2 JSON passes
        arc = sa.parse_v2(_v2_json(), shown, [], digest_date)
        assert arc.what.startswith("BRI bakal")
        assert arc.why_it_matters.startswith("Program ini")
        assert arc.watch_next

        # 1. Fabricated number refused
        with pytest.raises(Rejected) as exc_num:
            sa.parse_v2(
                _v2_json(why_it_matters="Program ini menyasar 9.999 nasabah baru di seluruh Indonesia."),
                shown,
                [],
                digest_date,
            )
        assert exc_num.value.reason == "number"

        # 2. Unattributed cause refused (causal_check)
        with pytest.raises(Rejected) as exc_cause:
            sa.parse_v2(
                _v2_json(why_it_matters="Penyaluran ini karena permintaan rumah subsidi meningkat."),
                shown,
                [],
                digest_date,
            )
        assert exc_cause.value.reason == "sebab"

        # 3. Unhedged future date refused (SYS-309)
        with pytest.raises(Rejected) as exc_date:
            sa.parse_v2(
                _v2_json(what="BRI menyalurkan KUR Perumahan Rp1 triliun bagi 4.265 nasabah pada 23 Desember 2026."),
                shown,
                [],
                digest_date,
            )
        assert exc_date.value.reason == "date"

        # 4. Uncorroborated entity slash refused (SYS-309)
        with pytest.raises(Rejected) as exc_ent:
            sa.parse_v2(
                _v2_json(why_it_matters="Amran/Sugiono mengawal langsung penyaluran KUR Perumahan Rp1 triliun."),
                shown,
                [],
                digest_date,
            )
        assert exc_ent.value.reason == "entity"

    def test_ac1_v2_editor_rejects_fabricated_number_in_stat_of_day(self):
        plan = _make_day_plan()
        cands = ne.candidates(plan.sections)
        bad_editor = json.dumps(
            {
                "duplikat": [],
                "hook": "Pasar menunggu arah kebijakan moneter hari ini.",
                "stat_of_day": "Suku bunga acuan melonjak ke 9,75% hari ini.",
                "utama": [1, 3, 5, 6, 2, 4],
                "ringkas_60_detik": [
                    {"id": 1, "kalimat": "Bank Indonesia menahan suku bunga acuan di level 6,00%."},
                    {"id": 3, "kalimat": "Adaro menganggarkan Rp12 triliun untuk ekspansi smelter aluminium."},
                    {"id": 5, "kalimat": "DPR mengesahkan revisi UU BUMN dalam rapat paripurna."},
                ],
            }
        )
        with pytest.raises(Rejected) as exc:
            ne.parse_editor(bad_editor, cands, fmt="v2", digest_date=D)
        assert exc.value.reason == "number"


class TestAC2FooterAndWordBudget:
    def test_ac2_v2_footer_from_copy_has_zero_bisa_keliru_exact_counts_and_word_budget(self, monkeypatch):
        monkeypatch.setenv("NEWSLETTER_FORMAT", "v2")
        plan = _make_day_plan()
        article_count = 1420
        outlet_count = 28
        summarizer = _StubbedV2Summarizer()

        group = frozenset({"holder", "adro", "aadi", "mdka"})
        tickers = {"adro": "ADRO", "aadi": "AADI", "mdka": "MDKA"}
        group_news = ne.GroupNews(
            named={300: {"adro"}},
            groups=[group],
            week={"adro": 20, "mdka": 9, "aadi": 4},
            tickers=tickers,
        )

        edition = ne.build(
            summarizer,
            plan.sections,
            plan.date,
            article_count,
            outlet_count,
            group_news=group_news,
        )
        assert edition is not None
        expected_base_footer = copy.footer_v2(article_count, outlet_count, arcs=False)

        assert hasattr(copy, "FOOTER_V2")
        assert "bisa keliru" not in copy.FOOTER_V2.lower()
        assert "bisa keliru" not in expected_base_footer.lower()
        assert "bisa keliru" not in edition.doc.footer.lower()
        assert "bisa keliru" not in edition.markdown.lower()

        assert expected_base_footer in edition.doc.footer
        assert expected_base_footer in edition.markdown
        assert copy.angka(article_count) in edition.doc.footer
        assert copy.angka(outlet_count) in edition.doc.footer

        assert edition.words <= ne.WORD_BUDGET
        assert ne.reader_words(edition.markdown) <= 1200

        # SYS-135 (#312) compatibility preserved
        adro_stories = [s for s in edition.stats()["stories"] if "Adaro" in s["judul"]]
        assert adro_stories and adro_stories[0]["terkait_tickers"] == ["MDKA", "AADI"]
        assert f"**{copy.GROUP_TERKAIT}** MDKA, AADI" in edition.markdown


class TestAC3V1Compatibility:
    def test_ac3_default_format_is_v1_and_v1_output_unchanged(self, monkeypatch):
        monkeypatch.delenv("NEWSLETTER_FORMAT", raising=False)
        assert constants.NEWSLETTER_FORMAT == "v1"

        plan = _make_day_plan()
        edition = ne.build(None, plan.sections, plan.date, 40, 10, fmt="v1")
        assert edition is not None
        assert edition.doc is not None
        assert edition.doc.format == "v1"

        cands = edition.trace["candidates"]
        choice = edition.trace["choice"]
        sekilas = edition.trace["kept"]
        expected_v1 = ne._markdown(
            {c.id: c for c in cands},
            choice,
            sekilas,
            edition.unsummarized,
            plan.date,
            40,
            10,
            sum(len(s["clusters"]) for s in plan.sections),
        )
        assert edition.markdown.encode("utf-8") == expected_v1.encode("utf-8")
        assert copy.footer(40, 10, arcs=False) in edition.markdown


class TestOfflineReplayV2:
    def test_five_day_offline_replay_v1_vs_v2_zero_db_writes(self, tmp_path):
        from scripts.experiments.replay_newsletter_v2 import replay_days

        plans = [_make_day_plan(D - timedelta(days=offset)) for offset in range(5)]
        result = replay_days(
            plans,
            summarizer_v1=None,
            summarizer_v2=_StubbedV2Summarizer(),
            out_dir=str(tmp_path),
        )
        assert len(result["days"]) == 5
        assert result["v2_all_within_budget"] is True
        assert result["v2_bisa_keliru_count"] == 0
        for day_res in result["days"]:
            assert day_res["v1"]["has_bisa_keliru"] is True
            assert day_res["v2"]["has_bisa_keliru"] is False
            assert day_res["v2"]["within_word_budget"] is True
            assert day_res["v2"]["words"] <= 1200
            assert (tmp_path / f"{day_res['date']}-v1.md").exists()
            assert (tmp_path / f"{day_res['date']}-v2.md").exists()
            assert (tmp_path / f"{day_res['date']}-v2-edition.json").exists()

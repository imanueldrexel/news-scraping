"""Additional unit tests for SYS-311 (#666) Smart Brevity v2 edge cases."""
import json
from datetime import date

import pytest

import newscrawler.core.newsletter_copy as copy
import newscrawler.core.newsletter_edition as ne
import newscrawler.core.newsletter_generator as ng
import newscrawler.core.story_arc as sa
from newscrawler.core.llm_json import Rejected
from newscrawler.core.story_summary import StorySummary
from newscrawler.core.thread_finder import TimelineItem


def test_footer_v2_arcs_and_plain_contain_no_bisa_keliru():
    plain = copy.footer_v2(1250, 24, arcs=False)
    arcs = copy.footer_v2(1250, 24, arcs=True)
    assert "bisa keliru" not in plain.lower()
    assert "bisa keliru" not in arcs.lower()
    assert "1.250" in plain and "24" in plain
    assert "1.250" in arcs and "24" in arcs
    assert "30 hari" in arcs


def test_parse_v2_with_timeline_validates_why_it_matters_independently():
    day = date(2026, 10, 12)
    shown = [
        "Prabowo Pimpin Rapat Karhutla di Istana\n"
        "Presiden Prabowo Subianto memimpin rapat terbatas kebakaran hutan dan lahan di Istana Negara, Senin (12/10/2026). "
        "Asap mengganggu 1.673 penerbangan domestik.",
        "Asap Karhutla Ganggu 1.673 Penerbangan\n"
        "Asap kebakaran hutan dan lahan mengganggu 1.673 penerbangan domestik, kata Kemenhub.",
    ]
    timeline = [
        TimelineItem(
            101,
            date(2026, 9, 23),
            "CNBC",
            "Prabowo Dapat Laporan 209 Ha Lahan Masih Terbakar",
            "Seskab melaporkan 209 hektare lahan masih terbakar.",
            0.83,
            10,
        ),
    ]

    def _payload(**override):
        data = {
            "sebab": [],
            "judul": "Prabowo pimpin rapat karhutla saat 1.673 penerbangan terganggu",
            "what": "Presiden Prabowo Subianto memimpin rapat terbatas karhutla di Istana Negara, Senin (12/10). Asap mengganggu 1.673 penerbangan domestik.",
            "why_it_matters": "Gangguan 1.673 penerbangan domestik berdampak langsung pada mobilitas penumpang.",
            "timeline": "Karhutla sudah menjadi perhatian Presiden sejak akhir September ketika 209 hektare lahan dilaporkan terbakar.",
            "watch_next": "",
            "sekilas": "Prabowo memimpin rapat terbatas karhutla di Istana.",
            "terkait": [0, 1],
            "tidak_terkait": [],
            "alur": [2],
        }
        data.update(override)
        return json.dumps(data, ensure_ascii=False)

    arc = sa.parse_v2(_payload(), shown, timeline, day)
    assert arc.what.startswith("Presiden Prabowo")
    assert arc.why_it_matters.startswith("Gangguan 1.673")
    assert arc.timeline_prose.startswith("Karhutla sudah")
    assert len(arc.alur_items) == 1

    # Fabricated number in why_it_matters is rejected even when timeline is populated
    with pytest.raises(Rejected) as exc_num:
        sa.parse_v2(
            _payload(why_it_matters="Gangguan mencapai 9.999 penerbangan domestik di seluruh Indonesia."),
            shown,
            timeline,
            day,
        )
    assert exc_num.value.reason == "number"

    # Unattributed cause in why_it_matters is rejected even when timeline is populated
    with pytest.raises(Rejected) as exc_cause:
        sa.parse_v2(
            _payload(why_it_matters="Gangguan penerbangan terjadi karena kelalaian pengelola lahan."),
            shown,
            timeline,
            day,
        )
    assert exc_cause.value.reason == "sebab"


def test_v2_render_enforces_word_budget_on_dense_edition():
    day = date(2026, 12, 16)
    long_text = " ".join(["berita"] * 45)
    sections = []
    for t_idx, topic in enumerate(
        ("markets", "macro_policy", "corporate", "politics_government", "tech_science", "international")
    ):
        clusters = []
        for c_idx in range(3):
            sid = t_idx * 100 + c_idx
            summary = StorySummary(
                judul=f"Judul panjang topik {topic} nomor {c_idx}",
                inti=f"Inti {topic} {c_idx} {long_text}.",
                poin=[],
                mengapa_penting=f"Penting {topic} {c_idx} {long_text}.",
                sekilas=f"Sekilas {topic} {c_idx} " + " ".join(["ringkas"] * 25) + ".",
                terkait=[0, 1],
                tidak_terkait=[],
            )
            arts = [
                {"sitemap_id": sid, "source": "BISNIS", "headline": summary.judul, "link": f"https://bisnis.example/{sid}", "l1_text": summary.inti},
                {"sitemap_id": sid + 50, "source": "KONTAN", "headline": summary.judul, "link": f"https://kontan.example/{sid}", "l1_text": summary.inti},
            ]
            clusters.append(
                ng.Story(
                    summary=summary,
                    outlets=[f"S{k}" for k in range(10 - c_idx)],
                    headline=summary.judul,
                    links=[{"source": a["source"], "link": a["link"], "headline": a["headline"]} for a in arts],
                    source_text=summary.inti,
                    articles=arts,
                    related=arts,
                )
            )
        sections.append({"topic": topic, "clusters": clusters})

    edition = ne.build(None, sections, day, 200, 18, fmt="v2")
    assert edition is not None
    assert edition.words <= ne.WORD_BUDGET
    assert ne.reader_words(edition.markdown) <= 1200

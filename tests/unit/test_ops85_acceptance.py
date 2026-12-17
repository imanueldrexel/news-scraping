"""OPS-85 (#671): Restyle Telegram phone PDF & teaser to Coastal Sky and fix USD/IDR BI-Rate % guard.

Offline acceptance tests for AC1-AC4.
"""
import importlib.util
import os
import re
from datetime import date
from types import SimpleNamespace

from pypdf import PdfReader
from reportlab.platypus.flowables import KeepTogether

import newscrawler.core.newsletter_generator as ng
from newscrawler.core.market_strip import build_market_strip
from newscrawler.core.newsletter_schema import (
    EditionDoc,
    LeadStory,
    MarketTicker,
    QuickHit,
    SourceRef,
)
from newscrawler.core.story_summary import StorySummary

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT_PATH = os.path.join(REPO_ROOT, "scripts", "run_scheduled_newsletter.py")
TARGET_DATE = date(2026, 12, 16)
WEB_URL = "https://berita.example.id/edisi/2026-12-16"

COASTAL_TOKENS = (
    "#E5F2FB",
    "#FCFDFE",
    "#162A3D",
    "#D97736",
    "#FFF9EA",
    "#E8F7F2",
)


def _load_scheduled_script():
    spec = importlib.util.spec_from_file_location("run_scheduled_newsletter_ops85", SCRIPT_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _realistic_v2_doc(quick_hit_count: int = 25) -> EditionDoc:
    quick_hits = [
        QuickHit(
            id=100 + i,
            topic="markets" if i % 2 == 0 else "macro_policy",
            section_short="Pasar" if i % 2 == 0 else "Makro",
            text=f"Berita sekilas nomor {i + 1} memuat perkembangan terbaru ekonomi dan kebijakan nasional hari ini.",
            guaranteed=(i < 4),
            source_url=f"https://kontan.example/sekilas-{i + 1}",
            source_name="Kontan",
        )
        for i in range(quick_hit_count)
    ]
    return EditionDoc(
        date=TARGET_DATE.isoformat(),
        title="Rangkuman Berita",
        dateline="Rabu, 16 Desember 2026 · ±5 menit baca",
        hook="Hari ini keputusan resmi dan angka besar datang bersamaan, dari dagang sampai arus mudik.",
        stat_of_day="3.122.765 kendaraan diprediksi keluar Jakarta saat Nataru, puncak 23 Desember 2026.",
        sixty_seconds=[
            "Indonesia dan AS menandatangani amendemen perjanjian dagang ART di sela KTT G20 Miami.",
            "BI naikkan suku bunga acuan jadi 6,25%, rupiah menguat ke Rp18.404.",
            "BI menyimulasikan dampak kenaikan BBM subsidi terhadap inflasi 2027.",
            "Korlantas memprediksi 3.122.765 kendaraan keluar Jakarta saat Nataru.",
        ],
        market_strip=[
            MarketTicker(
                symbol="IHSG",
                label="IHSG",
                value="5.076,01",
                change="0,87%",
                change_pct=-0.87,
                direction="down",
                source_url="https://investor.example/ihsg",
                source_name="Investor.id",
                verified_by_lake=True,
                as_of="2026-12-16",
            ),
            MarketTicker(
                symbol="USD/IDR",
                label="USD/IDR",
                value="Rp18.404",
                change="",
                change_pct=None,
                direction="up",
                source_url="https://cnbc.example/rupiah",
                source_name="CNBC Indonesia",
                as_of="2026-12-16",
            ),
            MarketTicker(
                symbol="EMAS_ANTAM",
                label="Emas Antam",
                value="Rp2.483.000 per gram",
                change="Rp12.000",
                change_pct=None,
                direction="up",
                source_url="https://investor.example/emas",
                source_name="Investor.id",
                as_of="2026-12-16",
            ),
            MarketTicker(
                symbol="MINYAK",
                label="Minyak Brent",
                value="US$ 83,17 per barel",
                change="1,9%",
                change_pct=-1.9,
                direction="down",
                source_url="https://kontan.example/minyak",
                source_name="Kontan",
                as_of="2026-12-16",
            ),
        ],
        lead_stories=[
            LeadStory(
                id=1,
                topic="macro_policy",
                section_name="Kebijakan & Makroekonomi",
                judul="Indonesia-AS teken amendemen perjanjian dagang ART",
                inti="Indonesia dan AS menandatangani amendemen Perjanjian Perdagangan Resiprokal di sela KTT G20 Miami.",
                poin=[
                    "Penandatanganan dilakukan Menko Perekonomian bersama USTR setelah perundingan intensif.",
                    "Amendemen merespons kebijakan tarif AS dan mengurangi risiko tarif tambahan.",
                ],
                mengapa_penting="Amendemen menjaga kepastian akses pasar ekspor dan melindungi sektor padat karya domestik.",
                portals=20,
                sources=[
                    SourceRef(outlet="Investor.id", url="https://investor.example/art", headline="Amendemen ART"),
                    SourceRef(outlet="CNBC Indonesia", url="https://cnbc.example/art", headline="RI-AS ART"),
                ],
                what="Indonesia dan AS menandatangani amendemen ART di Miami.",
                why_it_matters="Amendemen menjaga kepastian akses pasar ekspor dan melindungi sektor padat karya domestik.",
                watch_next="Pantau daftar komoditas prioritas yang mendapat pembebasan tarif pekan depan.",
            ),
            LeadStory(
                id=2,
                topic="law_crime",
                section_name="Hukum & Kriminal",
                judul="Polisi tangani sengketa kepengurusan organisasi di Menteng",
                inti="Kepolisian menarik laporan sengketa kepengurusan organisasi nasional ke tingkat Polda Metro Jaya.",
                poin=[
                    "Penyidik memeriksa saksi dari kedua kubu yang berselisih.",
                    "Kapolres menyebut insiden dipicu dualisme kepengurusan.",
                ],
                mengapa_penting="Penyelesaian hukum menentukan legalitas pengurus dan agenda organisasi tahun depan.",
                portals=19,
                sources=[
                    SourceRef(outlet="Kompas.com", url="https://kompas.example/sengketa", headline="Sengketa Menteng"),
                    SourceRef(outlet="Beritasatu", url="https://beritasatu.example/sengketa", headline="Kronologi"),
                ],
            ),
            LeadStory(
                id=3,
                topic="commodities_energy",
                section_name="Komoditas & Energi",
                judul="BI Simulasikan Dampak Kenaikan BBM Subsidi ke Inflasi 2027",
                inti="Bank Indonesia telah menyimulasikan dampak kenaikan harga BBM bersubsidi terhadap inflasi 2027.",
                prose=(
                    "Bank Indonesia sudah menyimulasikan dampak kenaikan harga BBM bersubsidi, termasuk Pertalite "
                    "dan Solar, terhadap inflasi 2027. Skenario itu belum masuk proyeksi dasar inflasi BI yang "
                    "masih di sasaran 2,5% plus minus 1%.\n\n"
                    "Simulasi ini memetakan dampak langsung ke inflasi dan dampak tidak langsung lewat kenaikan "
                    "biaya transportasi serta distribusi barang, termasuk pangan. Pemerintah membuka opsi "
                    "penyesuaian harga BBM subsidi tahun depan."
                ),
                portals=17,
                sources=[
                    SourceRef(outlet="Kontan", url="https://kontan.example/bbm", headline="Simulasi BI"),
                    SourceRef(outlet="IDX Channel", url="https://idx.example/bbm", headline="BI Siapkan Simulasi"),
                ],
                is_arc=True,
                why_it_matters="Simulasi ini memetakan dampak langsung ke inflasi dan biaya distribusi pangan.",
                watch_next="Keputusan resmi penyesuaian harga BBM subsidi menanti pembahasan APBN 2027.",
            ),
            LeadStory(
                id=4,
                topic="consumer",
                section_name="Konsumen & Bisnis",
                judul="3,1 Juta Kendaraan Bakal Keluar Jakarta Saat Nataru",
                inti="Korlantas Polri memprediksi 3.122.765 kendaraan meninggalkan Jakarta selama libur Nataru.",
                prose=(
                    "Korlantas Polri memprediksi 3.122.765 kendaraan akan meninggalkan Jakarta selama libur "
                    "Nataru 2026/2027. Puncak arus keluar Jakarta diperkirakan terjadi pada 23 Desember 2026 "
                    "dengan sekitar 205.000 kendaraan.\n\n"
                    "Jasa Marga memperkirakan 50% kendaraan mengarah ke Trans Jawa, 29% ke Merak, dan 20% ke "
                    "Bogor. Empat gerbang tol utama diprediksi menjadi pusat pergerakan arus lalu lintas."
                ),
                portals=9,
                sources=[
                    SourceRef(outlet="CNBC Indonesia", url="https://cnbc.example/nataru", headline="3,12 Juta Kendaraan"),
                    SourceRef(outlet="Kompas.com", url="https://kompas.example/nataru", headline="Puncak Nataru"),
                ],
                is_arc=True,
                watch_next="Puncak arus keluar Jakarta dijadwalkan 23 Desember 2026 bersamaan dengan WFA.",
            ),
        ],
        quick_hits=quick_hits,
        article_count=5397,
        outlet_count=33,
        digest_stories=96,
        footer=(
            "Disarikan dari 5.397 artikel di 33 portal berita Indonesia dengan konteks 30 hari terakhir. "
            "Setiap angka dan kutipan merujuk langsung ke artikel sumber di atas. Edisi lengkap memuat 96 berita."
        ),
        format="v2",
    )


def _read_pdf(path):
    reader = PdfReader(str(path))
    pages_text = [p.extract_text() or "" for p in reader.pages]
    uris = []
    for page in reader.pages:
        for annot in page.get("/Annots") or []:
            action = annot.get_object().get("/A") or {}
            if action.get("/URI"):
                uris.append(str(action["/URI"]))
    return pages_text, uris


def _plain(flowable):
    from reportlab.platypus import Paragraph

    if isinstance(flowable, Paragraph):
        return [flowable.getPlainText()]
    out = []
    for attr in ("_content", "_flowables"):
        for child in getattr(flowable, attr, None) or []:
            out += _plain(child)
    for row in getattr(flowable, "_cellvalues", None) or []:
        for cell in row:
            for child in (cell if isinstance(cell, list) else [cell]):
                out += _plain(child)
    if hasattr(flowable, "_flowable"):
        out += _plain(flowable._flowable)
    return out


def _cluster(judul: str, inti: str, *, headline: str = "", sekilas: str = "", source_text: str = "") -> ng.Story:
    h = headline or judul
    sk = sekilas or inti
    src = source_text or f"{h}\n{judul}. {inti} {sk}"
    summary = StorySummary(
        judul=judul,
        inti=inti,
        poin=[],
        mengapa_penting="",
        sekilas=sk,
        terkait=[0],
        tidak_terkait=[],
    )
    articles = [
        {
            "sitemap_id": 901,
            "source": "CNBC",
            "headline": h,
            "link": "https://cnbc.example/rupiah",
            "posted_at": 20261216,
            "l1_text": src,
        }
    ]
    return ng.Story(
        summary=summary,
        outlets=["CNBC", "KONTAN"],
        headline=h,
        links=[{"source": "CNBC", "link": "https://cnbc.example/rupiah", "headline": h}],
        source_text=src,
        articles=articles,
        related=articles,
    )


def test_ac1_edition_doc_pdf_uses_coastal_palette_sections_links_and_fixes_legacy_bold_link(tmp_path):
    from newscrawler.core import newsletter_pdf as npdf

    palette_values = {
        npdf.MASTHEAD_BG.upper(),
        npdf.PAPER_BG.upper(),
        npdf.INK_COLOR.upper(),
        npdf.CORAL_ACCENT.upper(),
        npdf.MARKET_BG.upper(),
        npdf.MINT_BG.upper(),
    }
    for token in COASTAL_TOKENS:
        assert token in palette_values, f"missing locked Coastal Sky token {token}"

    doc = _realistic_v2_doc(quick_hit_count=5)
    out_pdf = tmp_path / "2026-12-16-ringkas.pdf"
    rendered = npdf.render_edition_doc_pdf(doc, out_pdf)
    assert os.path.exists(rendered)

    pages_text, uris = _read_pdf(rendered)
    full_text = re.sub(r"\s+", " ", "\n".join(pages_text))

    assert "**" not in full_text
    for expected in (
        "Rangkuman Berita",
        "Hari ini keputusan resmi",
        "PAPAN PASAR",
        "5.076,01",
        "Rp18.404",
        "ANGKA HARI INI",
        "3.122.765 kendaraan",
        "Hari Ini dalam 60 Detik",
        "BERITA UTAMA",
        "Diberitakan 20 portal",
        "Mengapa penting:",
        "Pantau berikutnya:",
        "SEKILAS",
        "Disarikan dari 5.397 artikel",
    ):
        assert expected.lower() in full_text.lower(), f"missing {expected!r} in PDF text"

    for story in doc.lead_stories:
        for src in story.sources:
            assert src.url in uris, f"missing clickable link {src.url}"

    # Legacy Markdown inline bold-wrapped link must emit 0 literal '**'
    legacy_markup = npdf.inline("**[IHSG](https://x.co):** 5.000")
    assert "**" not in legacy_markup
    assert "<b>" in legacy_markup and 'href="https://x.co"' in legacy_markup


def test_ac2_realistic_edition_pdf_density_splits_stories_and_has_no_orphan_footer_page(tmp_path):
    from newscrawler.core.newsletter_pdf import build_edition_doc_story, render_edition_doc_pdf

    doc = _realistic_v2_doc(quick_hit_count=25)
    flow = build_edition_doc_story(doc)
    groups = [f for f in flow if isinstance(f, KeepTogether)]

    # Multi-paragraph arc stories must not wrap title + source links in one indivisible KeepTogether
    for arc_title in (
        "BI Simulasikan Dampak Kenaikan BBM Subsidi",
        "3,1 Juta Kendaraan Bakal Keluar Jakarta",
    ):
        head_groups = [g for g in groups if any(arc_title in t for t in _plain(g))]
        assert head_groups, f"missing KeepTogether head for {arc_title}"
        head_texts = _plain(head_groups[0])
        assert not any("Sumber:" in t for t in head_texts), (
            f"multi-paragraph story {arc_title!r} wrapped full story + Sumber in one KeepTogether"
        )

    out_pdf = tmp_path / "2026-12-16-ringkas.pdf"
    render_edition_doc_pdf(doc, out_pdf)
    pages_text, _ = _read_pdf(out_pdf)
    assert len(pages_text) >= 2

    all_text = "\n".join(pages_text)
    assert "**" not in all_text

    # Final page must contain story/Sekilas body content alongside the footer (never footer-only)
    last_page = pages_text[-1]
    assert "Disarikan dari 5.397 artikel" in last_page
    non_footer_lines = [
        line.strip()
        for line in last_page.splitlines()
        if line.strip()
        and "Rangkuman Berita ·" not in line
        and "Disarikan dari" not in line
        and "Setiap angka dan kutipan" not in line
        and "Edisi lengkap memuat" not in line
    ]
    assert len(non_footer_lines) >= 2, (
        f"final page is footer-only orphan page; last_page={last_page!r}"
    )


def test_ac3_deliver_uses_render_edition_doc_pdf_and_telegram_teaser_polished(tmp_path, monkeypatch):
    from newscrawler.core.newsletter_teaser import render_telegram_teaser

    script = _load_scheduled_script()
    doc = _realistic_v2_doc(quick_hit_count=4)

    tg = render_telegram_teaser(doc, WEB_URL)
    assert len(tg) <= 4096
    assert "Rangkuman Berita" in tg
    assert doc.hook in tg
    assert "Papan Pasar" in tg and "5.076,01" in tg and "Rp18.404" in tg
    assert WEB_URL in tg
    bullets = [line for line in tg.splitlines() if line.lstrip().startswith("• ")]
    assert 3 <= len(bullets) <= 4

    # _deliver() with EditionDoc JSON + NEWSLETTER_SEND_PDF=1 must call render_edition_doc_pdf
    digest_path = tmp_path / "2026-12-16.md"
    digest_path.write_text("# Rangkuman Berita\n", encoding="utf-8")
    edition_path = tmp_path / "2026-12-16-ringkas.md"
    edition_path.write_text("# Rangkuman Berita\n", encoding="utf-8")
    (tmp_path / "2026-12-16-edition.json").write_text(doc.to_json(), encoding="utf-8")

    monkeypatch.setenv("NEWSLETTER_SEND_PDF", "1")
    monkeypatch.setenv("NEWSLETTER_EMAIL_ENABLED", "0")
    monkeypatch.setenv("NEWSLETTER_WEB_BASE_URL", "https://berita.example.id")

    monkeypatch.syspath_prepend(os.path.dirname(SCRIPT_PATH))
    import notify_telegram

    tg_sent = []
    docs_sent = []
    called_doc_pdf = []

    monkeypatch.setattr(notify_telegram, "send_html", lambda text: tg_sent.append(text) or True)
    monkeypatch.setattr(notify_telegram, "send_document", lambda p, c="": docs_sent.append((p, c)) or True)
    monkeypatch.setattr(
        "newscrawler.core.newsletter_pdf.render_edition_pdf",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("should use render_edition_doc_pdf when EditionDoc exists")),
    )

    from newscrawler.core import newsletter_pdf as npdf

    orig_render = npdf.render_edition_doc_pdf

    def _spy_render(d, out_path):
        called_doc_pdf.append((d.date, str(out_path)))
        return orig_render(d, out_path)

    monkeypatch.setattr(npdf, "render_edition_doc_pdf", _spy_render)

    row = SimpleNamespace(article_count=5397, cluster_count=96, categories={})
    script._deliver(TARGET_DATE, str(digest_path), str(edition_path), row)

    assert len(called_doc_pdf) == 1
    assert called_doc_pdf[0][0] == "2026-12-16"
    assert called_doc_pdf[0][1].endswith("2026-12-16-ringkas.pdf")
    assert len(tg_sent) == 1
    assert len(docs_sent) == 1 and os.path.exists(docs_sent[0][0])


def test_ac4_market_strip_guards_bi_rate_and_inflation_pct_on_usd_idr():
    bi_rate_cluster = _cluster(
        judul="BI naikkan suku bunga acuan jadi 6,25 persen, rupiah menguat ke Rp18.404",
        inti="BI naikkan suku bunga acuan jadi 6,25 persen, rupiah menguat ke Rp18.404 per dolar AS.",
    )
    strip = build_market_strip([{"topic": "markets", "clusters": [bi_rate_cluster]}], TARGET_DATE)
    usd = next((t for t in strip if t.symbol == "USD/IDR"), None)
    assert usd is not None
    assert "Rp18.404" in usd.value
    assert usd.change == ""
    assert usd.change_pct is None

    bi_rate_short = _cluster(
        judul="BI-Rate 6,25%, rupiah melemah ke Rp18.404",
        inti="Pasca BI-Rate 6,25%, nilai tukar rupiah melemah ke Rp18.404 per dolar AS.",
    )
    strip2 = build_market_strip([{"topic": "markets", "clusters": [bi_rate_short]}], TARGET_DATE)
    usd2 = next((t for t in strip2 if t.symbol == "USD/IDR"), None)
    assert usd2 is not None
    assert "Rp18.404" in usd2.value
    assert usd2.change == ""
    assert usd2.change_pct is None

    inflation_cluster = _cluster(
        judul="Inflasi 2,8 persen, rupiah menguat ke Rp18.404",
        inti="Di tengah inflasi 2,8 persen, rupiah menguat ke Rp18.404 per dolar AS.",
    )
    strip3 = build_market_strip([{"topic": "markets", "clusters": [inflation_cluster]}], TARGET_DATE)
    usd3 = next((t for t in strip3 if t.symbol == "USD/IDR"), None)
    assert usd3 is not None
    assert "Rp18.404" in usd3.value
    assert usd3.change == ""
    assert usd3.change_pct is None

    genuine_fx = _cluster(
        judul="Rupiah menguat 0,45% ke Rp18.404",
        inti="Nilai tukar rupiah menguat 0,45% ke Rp18.404 per dolar AS pada perdagangan Rabu.",
    )
    strip4 = build_market_strip([{"topic": "markets", "clusters": [genuine_fx]}], TARGET_DATE)
    usd4 = next((t for t in strip4 if t.symbol == "USD/IDR"), None)
    assert usd4 is not None
    assert "Rp18.404" in usd4.value
    assert "0,45%" in usd4.change
    assert usd4.change_pct == 0.45

"""OPS-84 (#668): Responsive HTML email, Telegram/WhatsApp teaser card & phone-PDF whitespace fix.

Offline acceptance tests for AC1-AC4 using deterministic EditionDoc / 4-arc fixtures
and mocked email/Telegram transports.
"""
import importlib.util
import logging
import os
import re
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock

from pypdf import PdfReader
from reportlab.platypus.flowables import KeepTogether

from newscrawler.core.newsletter_schema import (
    EditionDoc,
    LeadStory,
    MarketTicker,
    QuickHit,
    SourceRef,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT_PATH = os.path.join(REPO_ROOT, "scripts", "run_scheduled_newsletter.py")
TARGET_DATE = date(2026, 10, 3)
WEB_URL = "https://berita.example.id/edisi/2026-10-03"

PALETTE_TOKENS = (
    "#E5F2FB",  # powder-sky masthead
    "#FCFDFE",  # warm milk paper
    "#162A3D",  # ocean navy ink
    "#D97736",  # sunlit coral accent
    "#FFF9EA",  # lemon-butter market strip
    "#E8F7F2",  # seafoam mint accents
)


def _load_scheduled_script():
    spec = importlib.util.spec_from_file_location("run_scheduled_newsletter_ops84", SCRIPT_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _sample_edition_doc(*, giant: bool = False) -> EditionDoc:
    pad = (" kata" * 400) if giant else ""
    return EditionDoc(
        date=TARGET_DATE.isoformat(),
        title="Rangkuman Berita",
        dateline="Sabtu, 3 Oktober 2026 · ±5 menit baca",
        sixty_seconds=[
            "IHSG & rupiah bergerak <2% saat *pasar* menanti BI Rate." + pad,
            "Adaro ekspansi smelter aluminium Rp12 triliun di Kalimantan.",
            "DPR sahkan revisi UU BUMN dalam rapat paripurna.",
        ],
        market_strip=[
            MarketTicker(
                symbol="IHSG",
                label="IHSG",
                value="7.320,45",
                change="+0,85%",
                change_pct=0.85,
                direction="up",
                source_url="https://kontan.example/ihsg",
                source_name="Kontan",
            ),
            MarketTicker(
                symbol="USD/IDR",
                label="USD/IDR",
                value="Rp16.250",
                change="-0,42%",
                change_pct=-0.42,
                direction="down",
                source_url="https://cnbc.example/rupiah",
                source_name="CNBC Indonesia",
            ),
            MarketTicker(
                symbol="EMAS_ANTAM",
                label="Emas Antam",
                value="Rp1.520.000",
                change="+Rp15.000",
                direction="up",
                source_url="https://kontan.example/emas",
                source_name="Kontan",
            ),
            MarketTicker(
                symbol="MINYAK",
                label="Minyak Brent",
                value="US$78,40",
                change="-1,20%",
                change_pct=-1.20,
                direction="down",
                source_url="https://bisnis.example/brent",
                source_name="Bisnis.com",
            ),
        ],
        lead_stories=[
            LeadStory(
                id=1,
                topic="macro_policy",
                section_name="Kebijakan & Makroekonomi",
                judul="BI tahan suku bunga 6,00% <script>alert(1)</script> & *jaga* _stabilitas_ `rupiah`",
                inti="Bank Indonesia mempertahankan BI Rate di 6,00% untuk menjaga stabilitas nilai tukar." + pad,
                poin=[
                    "Inflasi inti terjaga di kisaran target 2,5% ± 1%.",
                    "Kredit perbankan tumbuh 10,8% secara tahunan.",
                ],
                mengapa_penting="Suku bunga stabil memberi kepastian biaya dana bagi perbankan & emiten.",
                portals=14,
                sources=[
                    SourceRef(outlet="Kontan", url="https://kontan.example/bi-rate", headline="BI Tahan Suku Bunga"),
                    SourceRef(outlet="CNBC Indonesia", url="https://cnbc.example/bi-rate", headline="BI Rate Tetap 6%"),
                ],
            ),
            LeadStory(
                id=2,
                topic="corporate",
                section_name="Korporasi",
                judul="Adaro ekspansi smelter aluminium Rp12 triliun",
                inti="Adaro menganggarkan Rp12 triliun untuk memperluas kapasitas smelter baru." + pad,
                poin=["Target operasi komersial dimulai akhir 2027."],
                mengapa_penting="Hilirisasi aluminium memperkuat pendapatan non-batu bara grup.",
                portals=11,
                sources=[
                    SourceRef(outlet="Bisnis.com", url="https://bisnis.example/adaro", headline="Adaro Bangun Smelter"),
                    SourceRef(outlet="Investor.id", url="https://investor.example/adaro", headline="Capex Adaro Rp12 T"),
                ],
                terkait_tickers=["MDKA", "AADI"],
            ),
            LeadStory(
                id=3,
                topic="politics_government",
                section_name="Politik & Pemerintahan",
                judul="DPR sahkan revisi UU BUMN dalam paripurna",
                inti="DPR bersama pemerintah menyetujui revisi UU BUMN terkait tata kelola holding." + pad,
                poin=["Aturan pelaksana ditargetkan terbit dalam 90 hari."],
                mengapa_penting="Perubahan kewenangan holding berdampak pada dividen dan restrukturisasi BUMN.",
                portals=9,
                sources=[
                    SourceRef(outlet="Kompas.com", url="https://kompas.example/uu-bumn", headline="Revisi UU BUMN Sah"),
                    SourceRef(outlet="Tempo", url="https://tempo.example/uu-bumn", headline="Paripurna Sahkan UU BUMN"),
                ],
            ),
            LeadStory(
                id=4,
                topic="tech_science",
                section_name="Teknologi & Sains",
                judul="Komdigi terapkan registrasi kartu SIM biometrik",
                inti="Operator seluler wajib menerapkan verifikasi wajah untuk nomor prabayar baru." + pad,
                poin=["Masa transisi berlaku selama enam bulan."],
                mengapa_penting="Menekan penipuan digital dan penyalahgunaan nomor seluler.",
                portals=7,
                sources=[
                    SourceRef(outlet="detikcom", url="https://detik.example/sim-biometrik", headline="Aturan SIM Biometrik"),
                    SourceRef(outlet="CNN Indonesia", url="https://cnn.example/sim-biometrik", headline="Komdigi Wajibkan Biometrik"),
                ],
            ),
        ],
        quick_hits=[
            QuickHit(
                id=10,
                topic="markets",
                section_short="Pasar",
                text="OJK terbitkan aturan baru transaksi margin & <short-selling> di BEI.",
                source_url="https://kontan.example/ojk-margin",
                source_name="Kontan",
            ),
            QuickHit(
                id=11,
                topic="commodities_energy",
                section_short="Komoditas",
                text="Produksi batu bara nasional mencapai 620 juta ton hingga kuartal III.",
                source_url="https://bisnis.example/batu-bara",
                source_name="Bisnis.com",
            ),
            QuickHit(
                id=12,
                topic="international",
                section_short="Internasional",
                text="The Fed beri sinyal menahan suku bunga acuan pada pertemuan bulan depan.",
                source_url="https://cnbc.example/the-fed",
                source_name="CNBC Indonesia",
            ),
        ],
        article_count=1240,
        outlet_count=22,
        digest_stories=64,
        footer=(
            "Disarikan dari 1.240 artikel di 22 portal. "
            "Ringkasan ditulis AI dan bisa keliru; cek artikel aslinya untuk detail. "
            "Edisi lengkap memuat 64 berita."
        ),
        format="v2",
    )


def _plain(flowable):
    from reportlab.platypus import Paragraph

    if isinstance(flowable, Paragraph):
        return [flowable.getPlainText()]
    out = []
    for attr in ("_content", "_flowables"):
        for child in getattr(flowable, attr, None) or []:
            out += _plain(child)
    if hasattr(flowable, "_flowable"):
        out += _plain(flowable._flowable)
    return out


def test_ac1_render_email_html_palette_sections_links_and_escaping():
    from newscrawler.core.newsletter_html import render_email_html

    doc = _sample_edition_doc()
    html_out = render_email_html(doc, WEB_URL)

    lower_html = html_out.lower()
    for token in PALETTE_TOKENS:
        assert token.lower() in lower_html, f"missing palette token {token}"

    # Self-contained inline CSS, zero external CSS dependencies
    assert "style=" in lower_html
    assert not re.search(r"<link\b[^>]*rel=[\"']?stylesheet", lower_html)
    assert "@import" not in lower_html

    # Papan Pasar section and ticker values
    assert "Papan Pasar" in html_out
    for expected in ("7.320,45", "Rp16.250", "Rp1.520.000", "US$78,40"):
        assert expected in html_out

    # Every lead story's multi-source links
    for story in doc.lead_stories:
        for src in story.sources:
            assert src.url in html_out, f"missing source url {src.url}"
            assert src.outlet in html_out, f"missing source outlet {src.outlet}"

    # Sekilas section & items
    assert "Sekilas" in html_out
    assert "Produksi batu bara nasional mencapai 620 juta ton" in html_out
    assert "OJK terbitkan aturan baru transaksi margin" in html_out

    # Web edition CTA
    assert WEB_URL in html_out

    # All dynamic text HTML-escaped (no raw <script> or unescaped <short-selling>)
    assert "<script>alert(1)</script>" not in html_out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_out
    assert "<short-selling>" not in html_out
    assert "&lt;short-selling&gt;" in html_out


def test_ac2_telegram_and_whatsapp_teasers_content_length_and_escaping():
    from newscrawler.core.newsletter_teaser import (
        render_telegram_teaser,
        render_whatsapp_teaser,
    )

    doc = _sample_edition_doc()
    tg = render_telegram_teaser(doc, WEB_URL)
    wa = render_whatsapp_teaser(doc, WEB_URL)

    # Both <= 4,096 chars
    assert len(tg) <= 4096
    assert len(wa) <= 4096

    # Both include 1-line hook, compact Papan Pasar summary, 3-4 lead bullets, and web_url
    for label, text in (("telegram", tg), ("whatsapp", wa)):
        assert "Papan Pasar" in text, f"{label} missing Papan Pasar"
        assert "7.320,45" in text and "Rp16.250" in text, f"{label} missing market values"
        assert WEB_URL in text, f"{label} missing web_url"
        assert "IHSG" in text, f"{label} missing hook content"
        bullets = [line for line in text.splitlines() if line.lstrip().startswith(("• ", "- "))]
        assert 3 <= len(bullets) <= 4, f"{label} expected 3-4 lead bullets, got {len(bullets)}"
        assert "Adaro ekspansi smelter aluminium Rp12 triliun" in text
        assert "DPR sahkan revisi UU BUMN dalam paripurna" in text
        assert "Komdigi terapkan registrasi kartu SIM biometrik" in text

    # Telegram HTML escaping
    assert "<script>alert(1)</script>" not in tg
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in tg
    assert "&lt;2%" in tg and "&amp;" in tg

    # WhatsApp Markdown escaping (dynamic *, _, ` escaped while URL stays intact)
    assert r"\*pasar\*" in wa
    assert r"\*jaga\*" in wa
    assert r"\_stabilitas\_" in wa
    assert r"\`rupiah\`" in wa
    assert WEB_URL in wa

    # Giant EditionDoc must still stay <= 4,096 chars and keep web_url
    giant_doc = _sample_edition_doc(giant=True)
    tg_giant = render_telegram_teaser(giant_doc, WEB_URL)
    wa_giant = render_whatsapp_teaser(giant_doc, WEB_URL)
    assert len(tg_giant) <= 4096 and WEB_URL in tg_giant
    assert len(wa_giant) <= 4096 and WEB_URL in wa_giant


def test_ac3_deliver_no_pdf_sends_telegram_teaser_email_and_writes_whatsapp(tmp_path, monkeypatch):
    script = _load_scheduled_script()
    doc = _sample_edition_doc()

    digest_path = tmp_path / f"{TARGET_DATE.isoformat()}.md"
    digest_path.write_text("# Rangkuman Berita\n\n### Berita\n\n- Poin.\n", encoding="utf-8")
    edition_path = tmp_path / f"{TARGET_DATE.isoformat()}-ringkas.md"
    edition_path.write_text("# Rangkuman Berita\n\n## Berita Utama\n\n### Berita\n\nInti.\n", encoding="utf-8")
    edition_json = tmp_path / f"{TARGET_DATE.isoformat()}-edition.json"
    edition_json.write_text(doc.to_json(), encoding="utf-8")

    monkeypatch.setenv("NEWSLETTER_SEND_PDF", "0")
    monkeypatch.setenv("NEWSLETTER_EMAIL_ENABLED", "1")
    monkeypatch.setenv("NEWSLETTER_WEB_BASE_URL", "https://berita.example.id")

    monkeypatch.syspath_prepend(os.path.dirname(SCRIPT_PATH))
    import notify_email
    import notify_telegram

    tg_messages = []
    email_calls = []
    notes = []

    monkeypatch.setattr(notify_telegram, "send_html", lambda text: tg_messages.append(text) or True)
    monkeypatch.setattr(
        notify_telegram,
        "send_document",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("PDF upload should not run when NEWSLETTER_SEND_PDF=0")),
    )
    monkeypatch.setattr(
        notify_email,
        "send_email",
        lambda subject, html_body, text_body="", to_addrs=None: email_calls.append(
            {"subject": subject, "html_body": html_body, "text_body": text_body, "to_addrs": to_addrs}
        ) or True,
    )
    monkeypatch.setattr(
        "newscrawler.core.newsletter_pdf.render_edition_pdf",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("PDF render should not run when NEWSLETTER_SEND_PDF=0")),
    )
    monkeypatch.setattr(
        "newscrawler.core.newsletter_pdf.render_digest_pdf",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("Digest PDF render should not run when NEWSLETTER_SEND_PDF=0")),
    )
    monkeypatch.setattr(script, "_notify", notes.append)

    row = SimpleNamespace(article_count=1240, cluster_count=64, categories={})
    script._deliver(TARGET_DATE, str(digest_path), str(edition_path), row)

    assert len(tg_messages) == 1
    assert "Papan Pasar" in tg_messages[0]
    assert WEB_URL in tg_messages[0]

    assert len(email_calls) == 1
    assert "#e5f2fb" in email_calls[0]["html_body"].lower()
    assert "Papan Pasar" in email_calls[0]["html_body"]
    assert WEB_URL in email_calls[0]["html_body"]

    wa_file = tmp_path / f"{TARGET_DATE.isoformat()}-whatsapp.txt"
    assert wa_file.exists()
    wa_text = wa_file.read_text(encoding="utf-8")
    assert "Papan Pasar" in wa_text and WEB_URL in wa_text
    assert not (tmp_path / f"{TARGET_DATE.isoformat()}-ringkas.pdf").exists()
    assert notes == []


def test_ac3_phone_pdf_splits_3_and_4_flowable_arc_stories_cleanly(tmp_path, monkeypatch):
    from newscrawler.core.newsletter_pdf import build_edition_story, render_edition_pdf

    monkeypatch.setenv("NEWSLETTER_SEND_PDF", "1")
    arc_md = (
        "# Rangkuman Berita\n\n"
        "> Sabtu, 3 Oktober 2026 · ±5 menit baca\n\n"
        "## Berita Utama\n\n"
        # Arc 1: 4 flowables (title, para1, para2, baca_di)
        "### [Arc Satu Empat Flowable](https://arc.example/1)\n\n"
        "Paragraf pertama arc satu menjelaskan kejadian hari ini secara ringkas dan padat.\n\n"
        "Paragraf kedua arc satu merangkum latar belakang tiga puluh hari terakhir dan agenda berikutnya.\n\n"
        "**Diberitakan 12 portal** · [Baca di Kontan →](https://arc.example/1)\n\n"
        # Arc 2: 4 flowables (title, para1, para2, baca_di)
        "### [Arc Dua Empat Flowable](https://arc.example/2)\n\n"
        "Paragraf pertama arc dua membahas kebijakan suku bunga acuan bank sentral.\n\n"
        "Paragraf kedua arc dua mengulas dampak terhadap imbal hasil obligasi negara.\n\n"
        "**Diberitakan 9 portal** · [Baca di CNBC Indonesia →](https://arc.example/2)\n\n"
        # Arc 3: 3 flowables (title, para1, baca_di)
        "### [Arc Tiga Tiga Flowable](https://arc.example/3)\n\n"
        "Paragraf tunggal arc tiga memuat ringkasan ekspansi smelter aluminium nasional.\n\n"
        "**Diberitakan 8 portal** · [Baca di Bisnis.com →](https://arc.example/3)\n\n"
        # Arc 4: 3 flowables (title, para1, baca_di)
        "### [Arc Empat Tiga Flowable](https://arc.example/4)\n\n"
        "Paragraf tunggal arc empat membahas aturan registrasi kartu SIM biometrik.\n\n"
        "**Diberitakan 7 portal** · [Baca di detikcom →](https://arc.example/4)\n\n"
    )

    flow = build_edition_story(arc_md)
    groups = [f for f in flow if isinstance(f, KeepTogether)]

    # None of the 3- or 4-flowable arc stories should wrap title + trailing link in one KeepTogether
    for title in (
        "Arc Satu Empat Flowable",
        "Arc Dua Empat Flowable",
        "Arc Tiga Tiga Flowable",
        "Arc Empat Tiga Flowable",
    ):
        (head,) = [g for g in groups if any(title in t for t in _plain(g))]
        head_texts = _plain(head)
        assert not any("Baca di" in t for t in head_texts), (
            f"story {title!r} wrapped all flowables including trailing link in one KeepTogether: {head_texts}"
        )

    # 4-flowable stories keep [para2, baca_di] together as a separate trailing KeepTogether
    for para2_frag, link_frag in (
        ("latar belakang tiga puluh hari", "Baca di Kontan →"),
        ("imbal hasil obligasi negara", "Baca di CNBC Indonesia →"),
    ):
        (tail,) = [g for g in groups if any(para2_frag in t for t in _plain(g))]
        assert any(link_frag in t for t in _plain(tail))

    # End-to-end phone PDF render still contains all 4 stories and links
    md_file = tmp_path / "2026-10-03-ringkas.md"
    md_file.write_text(arc_md, encoding="utf-8")
    pdf_path = render_edition_pdf(str(md_file))
    pdf_text = "\n".join(p.extract_text() for p in PdfReader(pdf_path).pages)
    for expected in ("Arc Satu", "Arc Dua", "Arc Tiga", "Arc Empat", "Baca di Kontan", "Baca di detikcom"):
        assert expected in pdf_text


def test_ac4_transport_failures_logged_and_reported_without_changing_exit_code(tmp_path, monkeypatch, caplog):
    script = _load_scheduled_script()
    doc = _sample_edition_doc()

    digest_path = tmp_path / f"{TARGET_DATE.isoformat()}.md"
    digest_path.write_text("# Rangkuman Berita\n\n### Berita\n\n- Poin.\n", encoding="utf-8")
    edition_path = tmp_path / f"{TARGET_DATE.isoformat()}-ringkas.md"
    edition_path.write_text("# Rangkuman Berita\n\n## Berita Utama\n\n### Berita\n\nInti.\n", encoding="utf-8")
    (tmp_path / f"{TARGET_DATE.isoformat()}-edition.json").write_text(doc.to_json(), encoding="utf-8")

    monkeypatch.setenv("NEWSLETTER_SEND_PDF", "0")
    monkeypatch.setenv("NEWSLETTER_EMAIL_ENABLED", "1")
    monkeypatch.setenv("NEWSLETTER_WEB_BASE_URL", "https://berita.example.id")

    monkeypatch.syspath_prepend(os.path.dirname(SCRIPT_PATH))
    import notify_email
    import notify_telegram

    monkeypatch.setattr(
        notify_telegram,
        "send_html",
        lambda text: (_ for _ in ()).throw(RuntimeError("telegram timeout")),
    )
    monkeypatch.setattr(
        notify_email,
        "send_email",
        lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("smtp connection refused")),
    )

    service = MagicMock()
    path_obj = type("P", (str,), {"note": None, "edition": str(edition_path)})(str(digest_path))
    service.generate_newsletter.return_value = path_obj
    row = SimpleNamespace(
        file_path=str(digest_path),
        article_count=1240,
        cluster_count=64,
        categories={"_summaries": {"summarized": 64, "total": 64}},
    )

    monkeypatch.setattr("newscrawler.application.newsletter_app.build_newsletter_service", lambda: service)
    monkeypatch.setattr(
        "newscrawler.infrastructure.network.clients.sqlalchemy_client.SQLAlchemyClient",
        lambda: MagicMock(
            get_session=MagicMock(
                return_value=MagicMock(__enter__=lambda s: MagicMock(), __exit__=lambda s, *a: False)
            )
        ),
    )
    monkeypatch.setattr("newscrawler.tools.run_lock.refused_by_run_lock", lambda log: False)
    monkeypatch.setattr(script, "digest_row", lambda session, d: row)
    monkeypatch.setattr(script, "open_run_log", lambda d: (None, None))

    operator_notes = []
    monkeypatch.setattr(script, "_notify", operator_notes.append)

    with caplog.at_level(logging.WARNING):
        rc = script.main(["--date", TARGET_DATE.isoformat()])

    assert rc == 0, "transport failures must not change exit code 0 when digest was written"
    assert any("telegram" in note.lower() for note in operator_notes), f"Telegram failure not reported: {operator_notes}"
    assert any("email" in note.lower() for note in operator_notes), f"Email failure not reported: {operator_notes}"
    log_text = caplog.text.lower()
    assert "telegram" in log_text and "email" in log_text

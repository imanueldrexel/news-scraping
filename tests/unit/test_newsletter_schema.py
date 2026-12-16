"""Focused unit tests for newscrawler.core.newsletter_schema (SYS-310 #665)."""
import pytest

from newscrawler.core.newsletter_schema import (
    SCHEMA_VERSION,
    EditionDoc,
    LeadStory,
    MarketTicker,
    QuickHit,
    SourceRef,
    TimelinePoint,
    from_json,
    to_json,
)


def _sample_doc() -> EditionDoc:
    return EditionDoc(
        date="2026-12-16",
        title="Rangkuman Berita",
        dateline="Rabu, 16 Desember 2026 · ±5 menit baca",
        sixty_seconds=["BI tahan suku bunga acuan 6,00%.", "Adaro ekspansi smelter Rp12 triliun."],
        market_strip=[
            MarketTicker(
                symbol="IHSG",
                label="IHSG",
                value="7.320,45",
                change="0,85%",
                change_pct=0.85,
                direction="up",
                source_url="http://kontan.example/ihsg",
                source_name="Kontan",
                verified_by_lake=True,
                as_of="2026-12-16",
            ),
            MarketTicker(
                symbol="USD/IDR",
                label="USD/IDR",
                value="Rp16.250",
                change="0,42%",
                change_pct=-0.42,
                direction="down",
                as_of="2026-12-16",
            ),
        ],
        lead_stories=[
            LeadStory(
                id=1,
                topic="corporate",
                section_name="Korporasi",
                judul="Adaro ekspansi smelter aluminium Rp12 triliun",
                inti="Adaro menganggarkan Rp12 triliun untuk smelter baru.",
                poin=["Konstruksi dimulai kuartal II 2027."],
                mengapa_penting="Memperkuat hilirisasi mineral nasional.",
                prose="Adaro menganggarkan Rp12 triliun.\n\nProyek ini melanjutkan rencana 2025.",
                portals=12,
                sources=[
                    SourceRef(
                        outlet="Kontan",
                        url="http://kontan.example/adro",
                        headline="Adaro ekspansi smelter",
                        sitemap_id=203,
                    )
                ],
                timeline=[
                    TimelinePoint(
                        date="2026-11-10",
                        label="Adaro siapkan studi kelayakan smelter",
                        sitemap_id=150,
                        source="Bisnis.com",
                    )
                ],
                terkait_tickers=["MDKA", "AADI"],
                is_arc=True,
            )
        ],
        quick_hits=[
            QuickHit(
                id=2,
                topic="tech_science",
                section_short="Teknologi",
                text="Komdigi atur registrasi kartu SIM biometrik.",
                guaranteed=True,
                source_url="http://kontan.example/sim",
                source_name="Kontan",
            )
        ],
        article_count=120,
        outlet_count=15,
        digest_stories=34,
        unsummarized=1,
        editor_fallback=False,
        arcs_enabled=True,
        degraded_notice="Sebagian ringkasan tidak tersedia hari ini; 1 berita hanya ada di edisi lengkap.",
        footer="Disarikan dari 120 artikel di 15 portal.",
        format="v2",
    )


def test_edition_doc_json_roundtrip_preserves_all_fields():
    doc = _sample_doc()
    raw = to_json(doc)
    assert doc.schema_version == SCHEMA_VERSION
    assert "±5 menit baca" in raw
    restored = from_json(raw)
    assert restored == doc
    assert EditionDoc.from_json(doc.to_json()) == doc


def test_edition_doc_defaults_and_optional_none_fields():
    minimal = EditionDoc(date="2026-12-16", title="Rangkuman Berita", dateline="Rabu, 16 Desember 2026")
    assert from_json(to_json(minimal)) == minimal
    ticker = MarketTicker(symbol="MINYAK", label="Minyak Brent", value="US$78,40")
    assert ticker.change_pct is None
    assert MarketTicker.from_dict(
        {"symbol": "MINYAK", "label": "Minyak Brent", "value": "US$78,40"}
    ) == ticker


def test_from_json_rejects_invalid_payloads():
    with pytest.raises(ValueError):
        from_json("{not valid json")
    with pytest.raises(ValueError):
        from_json("[1, 2, 3]")

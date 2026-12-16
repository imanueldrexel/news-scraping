"""Focused unit tests for newscrawler.core.newsletter_html (OPS-84 #668)."""
from newscrawler.core.newsletter_html import (
    ACCENT_COLOR,
    INK_COLOR,
    MARKET_BG,
    MASTHEAD_BG,
    MINT_BG,
    PAPER_BG,
    render_email_html,
)
from newscrawler.core.newsletter_schema import (
    EditionDoc,
    LeadStory,
    MarketTicker,
    QuickHit,
    SourceRef,
)


def _doc(**overrides):
    defaults = dict(
        date="2026-10-03",
        title="Rangkuman Berita",
        dateline="Sabtu, 3 Oktober 2026 · ±5 menit baca",
        sixty_seconds=["Kalimat ringkas pertama."],
        market_strip=[
            MarketTicker(symbol="IHSG", label="IHSG", value="7.320,45", change="+0,85%", direction="up"),
        ],
        lead_stories=[
            LeadStory(
                id=1,
                topic="corporate",
                section_name="Korporasi",
                judul="Judul Utama",
                inti="Inti berita.",
                poin=["Poin satu."],
                mengapa_penting="Penting untuk pasar.",
                portals=5,
                sources=[
                    SourceRef(outlet="Kontan", url="https://kontan.example/1"),
                    SourceRef(outlet="Bisnis.com", url="https://bisnis.example/1"),
                ],
                terkait_tickers=["MDKA", "AADI"],
            )
        ],
        quick_hits=[
            QuickHit(
                id=2,
                topic="markets",
                section_short="Pasar",
                text="Berita sekilas.",
                source_url="https://cnbc.example/2",
                source_name="CNBC Indonesia",
            )
        ],
        footer="Footer edisi.",
    )
    defaults.update(overrides)
    return EditionDoc(**defaults)


def test_palette_tokens_and_table_layout():
    html = render_email_html(_doc(), "https://web.example/edisi/2026-10-03")
    for token in (MASTHEAD_BG, PAPER_BG, INK_COLOR, ACCENT_COLOR, MARKET_BG, MINT_BG):
        assert token in html
    assert 'role="presentation"' in html
    assert "Terkait (satu grup usaha):" in html
    assert "MDKA, AADI" in html


def test_arc_story_renders_prose_paragraphs():
    arc = LeadStory(
        id=1,
        topic="macro_policy",
        section_name="Makro",
        judul="Arc Makro",
        inti="Inti singkat.",
        prose="Paragraf pertama arc.\n\nParagraf kedua arc.",
        is_arc=True,
        portals=8,
        sources=[SourceRef(outlet="Tempo", url="https://tempo.example/arc")],
    )
    html = render_email_html(_doc(lead_stories=[arc]), "https://web.example/edisi/2026-10-03")
    assert "Paragraf pertama arc." in html
    assert "Paragraf kedua arc." in html


def test_unsafe_javascript_urls_are_dropped():
    story = LeadStory(
        id=1,
        topic="markets",
        section_name="Pasar",
        judul="XSS Test",
        inti="Inti",
        sources=[SourceRef(outlet="Evil", url="javascript:alert(1)")],
    )
    html = render_email_html(_doc(lead_stories=[story]), "javascript:alert(2)")
    assert "javascript:" not in html.lower()


def test_degraded_notice_is_escaped_and_rendered():
    html = render_email_html(_doc(degraded_notice="<b>Peringatan</b> & catatan"), "")
    assert "&lt;b&gt;Peringatan&lt;/b&gt; &amp; catatan" in html
    assert "<b>Peringatan</b>" not in html

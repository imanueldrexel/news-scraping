"""Focused unit tests for newscrawler.core.newsletter_teaser (OPS-84 #668)."""
from newscrawler.core.newsletter_schema import EditionDoc, LeadStory, MarketTicker
from newscrawler.core.newsletter_teaser import (
    TEASER_MAX_CHARS,
    render_telegram_teaser,
    render_whatsapp_teaser,
)


def _doc(leads=5, sixty=None):
    return EditionDoc(
        date="2026-10-03",
        title="Rangkuman Berita",
        dateline="Sabtu, 3 Okt 2026",
        sixty_seconds=sixty if sixty is not None else ["Hook baris pertama\ndengan baris baru."],
        market_strip=[
            MarketTicker(symbol="IHSG", label="IHSG", value="7.320,45", change="+0,85%", direction="up"),
            MarketTicker(symbol="USD/IDR", label="USD/IDR", value="Rp16.250", change="-0,42%", direction="down"),
        ],
        lead_stories=[
            LeadStory(
                id=i,
                topic="markets",
                section_name="Pasar",
                judul=f"Berita Utama {i}",
                inti=f"Inti {i}",
            )
            for i in range(1, leads + 1)
        ],
    )


def test_hook_is_collapsed_to_single_line_and_capped_at_4_leads():
    doc = _doc(leads=6)
    tg = render_telegram_teaser(doc, "https://web.example/edisi/2026-10-03")
    wa = render_whatsapp_teaser(doc, "https://web.example/edisi/2026-10-03")
    assert "Hook baris pertama dengan baris baru." in tg
    assert "Hook baris pertama dengan baris baru." in wa
    assert tg.count("• ") == 4
    assert wa.count("• ") == 4
    assert "Berita Utama 5" not in tg and "Berita Utama 5" not in wa


def test_fallback_hook_uses_first_lead_when_sixty_seconds_empty():
    doc = _doc(leads=3, sixty=[])
    tg = render_telegram_teaser(doc, "https://web.example/edisi/2026-10-03")
    wa = render_whatsapp_teaser(doc, "https://web.example/edisi/2026-10-03")
    assert "<i>Berita Utama 1</i>" in tg
    assert "_Berita Utama 1_" in wa


def test_whatsapp_escapes_tilde_and_backtick_and_preserves_underscores_in_url():
    doc = _doc(leads=3, sixty=["Harga ~turun~ di `pasar` _lokal_ *hari ini*."])
    url = "https://web.example/edisi/2026_10_03"
    wa = render_whatsapp_teaser(doc, url)
    assert r"\~turun\~" in wa
    assert r"\`pasar\`" in wa
    assert r"\_lokal\_" in wa
    assert r"\*hari ini\*" in wa
    assert url in wa


def test_extreme_inputs_never_exceed_4096_chars():
    doc = _doc(leads=4, sixty=["x" * 6000])
    for story in doc.lead_stories:
        story.judul = "y" * 2000
    url = "https://web.example/edisi/2026-10-03"
    tg = render_telegram_teaser(doc, url)
    wa = render_whatsapp_teaser(doc, url)
    assert len(tg) <= TEASER_MAX_CHARS and url in tg
    assert len(wa) <= TEASER_MAX_CHARS and url in wa

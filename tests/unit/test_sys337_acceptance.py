"""Frozen acceptance tests for SYS-337 (#701, ADR-050):
Multi-profile autonomous briefing compiler (briefing_profiles, event_summaries_cache,
zero-LLM flash cards, ADR-037 commercial shield, source_check & Pasal 93 guardrails).
"""
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Dict, List, Tuple

import pytest

from newscrawler.core.briefing_compiler import (
    MAX_TELEGRAM_CHARS,
    BriefingEvent,
    BriefingProfile,
    FlashAlert,
    InMemorySummaryCache,
    SourceArticle,
    compile_flash_card,
    compile_profile_briefing,
    has_actionable_pasal93,
    resolve_profile_output_dir,
    verify_summary_numbers,
)


def _sample_event(
    event_id: int = 101,
    headline: str = "OJK terbitkan aturan baru likuiditas perbankan",
    body_only_prose: str = "Paragraf eksklusif berbayar: saham BBCA diperdagangkan Rp 9.250 hari ini.",
    outlet: str = "Bisnis.com",
    url: str = "https://finansial.bisnis.com/read/20261218/ojk-likuiditas",
    paywalled: bool = True,
) -> BriefingEvent:
    return BriefingEvent(
        event_id=event_id,
        event_date=date(2026, 12, 18),
        label=headline,
        topic="markets",
        entity_ids=(29,),
        entity_names=("Otoritas Jasa Keuangan",),
        media_group_count=4,
        ews_tier="WATCH",
        w_eff_note="W_eff 12.5%",
        articles=(
            SourceArticle(
                sitemap_id=5001,
                headline=headline,
                outlet=outlet,
                url=url,
                published_at=datetime(2026, 12, 18, 2, 30, tzinfo=timezone.utc),
                extracted_text=(
                    "OJK merilis aturan rasio likuiditas bank sebesar 12 persen pada 18 Desember 2026. "
                    + body_only_prose
                ),
                paywalled=paywalled,
            ),
        ),
    )


class _SpySummarizer:
    def __init__(self, responses: Dict[int, Tuple[str, float]] = None, fail_on_call: bool = False):
        self.responses = responses or {}
        self.fail_on_call = fail_on_call
        self.calls: List[int] = []

    def summarize_event(self, event: BriefingEvent, prompt_version: str) -> Tuple[str, float]:
        if self.fail_on_call:
            raise AssertionError("LLM summarizer must not be called in zero-LLM mode")
        self.calls.append(event.event_id)
        return self.responses.get(
            event.event_id,
            ("OJK merilis aturan rasio likuiditas bank sebesar 12 persen pada 18 Desember 2026.", 0.0002),
        )


def test_commercial_profile_emits_headline_outlet_link_with_zero_llm_and_zero_body_prose_or_prices():
    profile = BriefingProfile(
        profile_id="commercial_bank_desk",
        name="Commercial Bank Desk",
        watch_id=10,
        persona="equity_fund",
        delivery_mode="headline_link_only",
        is_owner_internal=False,
        legal_clearance_ref=None,
        schedule_cron="30 6 * * *",
        channels=("daily_html", "telegram_digest"),
        output_dir="data/briefings/commercial_bank_desk",
    )
    body_secret = "Paragraf eksklusif berbayar: saham BBCA diperdagangkan Rp 9.250 hari ini."
    event = _sample_event(body_only_prose=body_secret, paywalled=True)
    spy = _SpySummarizer(fail_on_call=True)
    cache = InMemorySummaryCache()

    result = compile_profile_briefing(
        profile=profile,
        digest_date=date(2026, 12, 18),
        events=[event],
        summary_cache=cache,
        summarizer=spy,
        idx_disclosures=None,
    )

    assert result.llm_calls == 0
    assert result.llm_cost_usd == 0.0
    assert result.edition_doc.market_strip == []
    assert len(result.edition_doc.lead_stories) == 1

    story = result.edition_doc.lead_stories[0]
    assert event.label in story.judul
    assert story.prose == ""
    assert story.poin == []
    assert story.mengapa_penting == ""
    assert story.sources[0].outlet == "Bisnis.com"
    assert story.sources[0].url == "https://finansial.bisnis.com/read/20261218/ojk-likuiditas"

    for rendered in (result.html, result.telegram_text, story.inti):
        assert body_secret not in rendered
        assert "Rp 9.250" not in rendered
    assert "Bisnis.com" in result.html
    assert "[Paywall]" in result.html
    assert "https://finansial.bisnis.com/read/20261218/ojk-likuiditas" in result.html


def test_flash_card_makes_zero_llm_calls_and_respects_telegram_4096_limit():
    profile = BriefingProfile(
        profile_id="corpsec_internal",
        name="CorpSec Internal",
        watch_id=11,
        persona="corpsec_ir",
        delivery_mode="private_internal_summary",
        is_owner_internal=True,
        legal_clearance_ref=None,
        schedule_cron="30 6 * * *",
        channels=("flash_card",),
        output_dir="data/briefings/corpsec_internal",
    )
    alert = FlashAlert(
        kind="SILENCE_GAP",
        entity_name="Aneka Tambang",
        headline="A" * 4500,
        outlet="Kontan",
        url="https://investasi.kontan.co.id/news/antm-crisis",
        detected_at=datetime(2026, 12, 18, 4, 15, tzinfo=timezone.utc),
        tier="CRITICAL",
        metadata={"silence_gap_hours": 5.2, "independent_portals": 4},
    )

    card = compile_flash_card(alert=alert, profile=profile)

    assert card.llm_calls == 0
    assert card.llm_cost_usd == 0.0
    assert len(card.text) < MAX_TELEGRAM_CHARS
    assert "SILENCE_GAP" in card.text
    assert "Aneka Tambang" in card.text
    assert "https://investasi.kontan.co.id/news/antm-crisis" in card.text
    assert "WIB" in card.text


def test_source_check_rejects_unsupported_numbers_and_falls_back_to_headline_link():
    event = _sample_event()
    verified, bad = verify_summary_numbers(
        "OJK menaikkan rasio likuiditas menjadi 88 persen.",
        [a.extracted_text for a in event.articles],
    )
    assert verified is False
    assert bad == "88"

    profile = BriefingProfile(
        profile_id="owner_equity",
        name="Owner Equity",
        watch_id=12,
        persona="equity_fund",
        delivery_mode="private_internal_summary",
        is_owner_internal=True,
        legal_clearance_ref=None,
        schedule_cron="30 6 * * *",
        channels=("daily_html", "telegram_digest"),
        output_dir="data/briefings/owner_equity",
    )
    hallucinated = "OJK menaikkan rasio likuiditas bank menjadi 88 persen tahun ini."
    spy = _SpySummarizer(responses={101: (hallucinated, 0.0002)})
    cache = InMemorySummaryCache()

    result = compile_profile_briefing(
        profile=profile,
        digest_date=date(2026, 12, 18),
        events=[event],
        summary_cache=cache,
        summarizer=spy,
        idx_disclosures=None,
    )

    assert result.unsupported_numbers_emitted == 0
    assert result.vetoed_summaries == 1
    assert "88 persen" not in result.html
    assert "88 persen" not in result.telegram_text
    assert event.label in result.html
    assert event.articles[0].url in result.html


@pytest.mark.parametrize(
    "text",
    [
        "Analis memberikan rekomendasi beli saham BBCA.",
        "Sekuritas merilis rekomendasi jual untuk emiten komoditas.",
        "Target harga ditetapkan di Rp 10.500 per saham.",
        "Riset tersebut mempertahankan buy rating untuk kuartal IV.",
        "Konsensus pasar menunjukkan strong buy pasca laporan keuangan.",
        "Investor disarankan beli saat terjadi koreksi.",
        "Pelaku pasar disarankan jual menjelang keputusan suku bunga.",
    ],
)
def test_actionable_pasal93_phrases_are_vetoed(text):
    assert has_actionable_pasal93(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "Tekanan inflasi mempengaruhi daya beli masyarakat di kuartal ketiga.",
        "HUMI beli kapal tanker baru senilai US$15 juta untuk ekspansi armada.",
        "Transaksi jual beli properti komersial stabil sepanjang Desember.",
    ],
)
def test_ordinary_beli_jual_phrases_pass_pasal93(text):
    assert has_actionable_pasal93(text) is False


def test_pasal93_veto_falls_back_to_headline_link_in_compiler():
    profile = BriefingProfile(
        profile_id="owner_ministry",
        name="Owner Ministry",
        watch_id=13,
        persona="ministry_reg",
        delivery_mode="private_internal_summary",
        is_owner_internal=True,
        legal_clearance_ref=None,
        schedule_cron="30 6 * * *",
        channels=("daily_html", "telegram_digest"),
        output_dir="data/briefings/owner_ministry",
    )
    event = _sample_event()
    spy = _SpySummarizer(
        responses={101: ("Analis memberikan rekomendasi beli terkait aturan likuiditas 12 persen.", 0.0002)}
    )
    cache = InMemorySummaryCache()

    result = compile_profile_briefing(
        profile=profile,
        digest_date=date(2026, 12, 18),
        events=[event],
        summary_cache=cache,
        summarizer=spy,
        idx_disclosures=None,
    )

    assert result.actionable_pasal93_emitted == 0
    assert result.vetoed_summaries == 1
    assert "rekomendasi beli" not in result.html.lower()
    assert "rekomendasi beli" not in result.telegram_text.lower()
    assert event.label in result.html


def test_missing_idx_disclosures_omits_disclosure_cards_cleanly():
    profile = BriefingProfile(
        profile_id="owner_corpsec",
        name="Owner CorpSec",
        watch_id=14,
        persona="corpsec_ir",
        delivery_mode="private_internal_summary",
        is_owner_internal=True,
        legal_clearance_ref=None,
        schedule_cron="30 6 * * *",
        channels=("daily_html",),
        output_dir="data/briefings/owner_corpsec",
    )
    event = _sample_event()
    spy = _SpySummarizer()
    cache = InMemorySummaryCache()

    result = compile_profile_briefing(
        profile=profile,
        digest_date=date(2026, 12, 18),
        events=[event],
        summary_cache=cache,
        summarizer=spy,
        idx_disclosures=None,
    )

    assert result.disclosure_cards == ()
    assert "Keterbukaan Informasi IDX" not in result.html


def test_ac4_non_owner_private_summary_requires_legal_clearance_ref():
    with pytest.raises(ValueError, match="legal_clearance_ref"):
        BriefingProfile(
            profile_id="ext_fund",
            name="External Fund",
            watch_id=15,
            persona="equity_fund",
            delivery_mode="private_internal_summary",
            is_owner_internal=False,
            legal_clearance_ref=None,
            schedule_cron="30 6 * * *",
            channels=("daily_html",),
            output_dir="data/briefings/ext_fund",
        )

    with pytest.raises(ValueError, match="legal_clearance_ref"):
        BriefingProfile(
            profile_id="ext_fund_blank",
            name="External Fund Blank",
            watch_id=15,
            persona="equity_fund",
            delivery_mode="private_internal_summary",
            is_owner_internal=False,
            legal_clearance_ref="   ",
            schedule_cron="30 6 * * *",
            channels=("daily_html",),
            output_dir="data/briefings/ext_fund_blank",
        )

    cleared = BriefingProfile(
        profile_id="ext_fund_cleared",
        name="External Fund Cleared",
        watch_id=15,
        persona="equity_fund",
        delivery_mode="private_internal_summary",
        is_owner_internal=False,
        legal_clearance_ref="OWNER-LEGAL-2026-001",
        schedule_cron="30 6 * * *",
        channels=("daily_html",),
        output_dir="data/briefings/ext_fund_cleared",
    )
    assert cleared.legal_clearance_ref == "OWNER-LEGAL-2026-001"


def test_shared_cache_dedups_across_profiles_and_isolates_output_paths(tmp_path: Path):
    cache = InMemorySummaryCache()
    spy = _SpySummarizer()
    event = _sample_event(event_id=202)

    for pid, persona in (("internal_a", "corpsec_ir"), ("internal_b", "equity_fund")):
        profile = BriefingProfile(
            profile_id=pid,
            name=pid,
            watch_id=20,
            persona=persona,
            delivery_mode="private_internal_summary",
            is_owner_internal=True,
            legal_clearance_ref=None,
            schedule_cron="30 6 * * *",
            channels=("daily_html",),
            output_dir=str(tmp_path / pid),
        )
        compile_profile_briefing(
            profile=profile,
            digest_date=date(2026, 12, 18),
            events=[event],
            summary_cache=cache,
            summarizer=spy,
            idx_disclosures=None,
        )

    assert spy.calls == [202]

    safe_dir = resolve_profile_output_dir(tmp_path, "internal_a", date(2026, 12, 18))
    assert safe_dir == (tmp_path / "internal_a" / "2026-12-18").resolve()

    with pytest.raises(ValueError):
        resolve_profile_output_dir(tmp_path, "../escape", date(2026, 12, 18))

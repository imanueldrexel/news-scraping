"""SYS-336 (#700, ADR-049) frozen unit acceptance tests (AC1 & AC3 pre-flight)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from newscrawler.core.silence_gap import (
    ArticleStatementInput,
    EventVoiceInput,
    QuoteVoiceInput,
    compute_event_voice_balance,
    evaluate_role_text_preflight,
    is_event_silence_gap_eligible,
)

BASE_TIME = datetime(2026, 12, 20, 8, 0, tzinfo=timezone.utc)


def _reg_quote(
    sitemap_id: int,
    source: str,
    offset_hours: float,
    *,
    speaker_entity_id: int = 900,
    speaker_org_id: int = 800,
    speaker_org_name: str = "Otoritas Jasa Keuangan",
    speaker_role: str = "Kepala Eksekutif Pengawas Pasar Modal OJK",
    is_canonical: bool = True,
) -> QuoteVoiceInput:
    return QuoteVoiceInput(
        sitemap_id=sitemap_id,
        source=source,
        speaker_entity_id=speaker_entity_id,
        speaker_org_id=speaker_org_id,
        speaker_org_name=speaker_org_name,
        speaker_role=speaker_role,
        is_former_speaker=False,
        is_canonical_quote=is_canonical,
        quote_text="OJK sedang melakukan pemeriksaan mendalam atas transaksi tidak wajar tersebut.",
        published_at=BASE_TIME + timedelta(hours=offset_hours),
    )


class TestAC1SilenceGapRules:
    """AC1: material/SUSPENSI-UMA gating, >=3 regulator/external quotes, >=3 independent portals, >=4h, Corsec/self suppression, former-officer guard."""

    def test_triggers_on_suspensi_uma_with_3_quotes_3_independent_groups_and_4h(self):
        ev = EventVoiceInput(
            event_id=101,
            target_entity_id=10,
            target_entity_name="PT Bank Nusantara Tbk",
            target_ticker="BNUS",
            is_watched=True,
            event_types=("other",),
            headline="BEI Suspensi Saham BNUS Usai Temuan OJK",
            tags=("SUSPENSI/UMA",),
            quotes=(
                _reg_quote(1, "KOMPAS", 0.0, speaker_entity_id=901),
                _reg_quote(2, "DETIK", 1.5, speaker_entity_id=902, speaker_org_name="Bursa Efek Indonesia"),
                _reg_quote(3, "TEMPO", 3.0, speaker_entity_id=903, speaker_org_name="KPK"),
            ),
            as_of=BASE_TIME + timedelta(hours=4.5),
        )
        res = compute_event_voice_balance(ev)
        assert res.self_quote_count == 0
        assert res.regulator_quote_count == 3
        assert res.external_quote_count == 0
        assert res.independent_portal_count == 3
        assert res.silence_gap_hours is not None and res.silence_gap_hours >= 4.0
        assert res.silence_gap_triggered is True

    def test_triggers_on_alert_eligible_event_type_and_strictly_rejects_browse_only(self):
        # Default SYS-322 manifest marks all 16 classes browse_only -> rejected without [SUSPENSI/UMA]
        assert is_event_silence_gap_eligible(("earnings_report",), headline="Laba BNUS Turun") is False
        assert is_event_silence_gap_eligible(("legal_case",), headline="Gugatan Terhadap BNUS") is False
        assert is_event_silence_gap_eligible(("other",), headline="Saham BNUS Disuspensi BEI") is True

        # With an ADR-035 alert_eligible class explicitly enabled in manifest, that class passes while browse_only still fails
        quotes = (
            _reg_quote(1, "KOMPAS", 0.0, speaker_entity_id=901),
            _reg_quote(2, "DETIK", 1.0, speaker_entity_id=902),
            _reg_quote(3, "TEMPO", 2.0, speaker_entity_id=903),
        )
        eligible_ev = EventVoiceInput(
            event_id=102,
            target_entity_id=10,
            target_entity_name="PT Bank Nusantara Tbk",
            is_watched=True,
            event_types=("legal_case",),
            headline="KPK Periksa Kasus Kredit Bermasalah Bank Nusantara",
            quotes=quotes,
            as_of=BASE_TIME + timedelta(hours=5.0),
        )
        browse_only_ev = EventVoiceInput(
            event_id=103,
            target_entity_id=10,
            target_entity_name="PT Bank Nusantara Tbk",
            is_watched=True,
            event_types=("earnings_report",),
            headline="Pendapatan Bank Nusantara Kuartal III",
            quotes=quotes,
            as_of=BASE_TIME + timedelta(hours=5.0),
        )
        assert compute_event_voice_balance(eligible_ev, alert_eligible_types=frozenset({"legal_case"})).silence_gap_triggered is True
        assert compute_event_voice_balance(browse_only_ev, alert_eligible_types=frozenset({"legal_case"})).silence_gap_triggered is False

    def test_corsec_quote_and_official_issuer_statement_suppress_alert(self):
        reg_quotes = (
            _reg_quote(1, "KOMPAS", 0.0, speaker_entity_id=901),
            _reg_quote(2, "DETIK", 1.0, speaker_entity_id=902),
            _reg_quote(3, "TEMPO", 2.0, speaker_entity_id=903),
        )
        corsec_quote = QuoteVoiceInput(
            sitemap_id=4,
            source="BISNIS",
            speaker_entity_id=501,
            speaker_org_id=10,
            speaker_org_name="PT Bank Nusantara Tbk",
            speaker_role="Corporate Secretary PT Bank Nusantara Tbk",
            is_former_speaker=False,
            is_corsec_or_spokesperson=True,
            is_canonical_quote=True,
            quote_text="Perseroan menghormati proses pemeriksaan OJK dan operasional berjalan normal.",
            published_at=BASE_TIME + timedelta(hours=2.5),
        )
        ev_corsec = EventVoiceInput(
            event_id=104,
            target_entity_id=10,
            target_entity_name="PT Bank Nusantara Tbk",
            is_watched=True,
            headline="BEI Suspensi Saham Bank Nusantara",
            tags=("SUSPENSI/UMA",),
            quotes=reg_quotes + (corsec_quote,),
            as_of=BASE_TIME + timedelta(hours=5.0),
        )
        res_corsec = compute_event_voice_balance(ev_corsec)
        assert res_corsec.self_quote_count == 1
        assert res_corsec.first_self_at == BASE_TIME + timedelta(hours=2.5)
        assert res_corsec.silence_gap_triggered is False

        # Official written statement without a named PERSON quote also suppresses
        ev_written = EventVoiceInput(
            event_id=105,
            target_entity_id=10,
            target_entity_name="PT Bank Nusantara Tbk",
            target_ticker="BNUS",
            is_watched=True,
            headline="BEI Suspensi Saham BNUS",
            tags=("SUSPENSI/UMA",),
            quotes=reg_quotes,
            articles=(
                ArticleStatementInput(
                    sitemap_id=5,
                    source="KONTAN",
                    text="Dalam keterbukaan informasi BEI, manajemen PT Bank Nusantara Tbk menyatakan seluruh kewajiban perseroan tetap terpenuhi.",
                    published_at=BASE_TIME + timedelta(hours=3.0),
                ),
            ),
            as_of=BASE_TIME + timedelta(hours=5.0),
        )
        res_written = compute_event_voice_balance(ev_written)
        assert res_written.self_quote_count >= 1
        assert res_written.silence_gap_triggered is False

        # Non-response mention ("belum memberikan tanggapan") must NOT suppress
        ev_no_comment = EventVoiceInput(
            event_id=106,
            target_entity_id=10,
            target_entity_name="PT Bank Nusantara Tbk",
            target_ticker="BNUS",
            is_watched=True,
            headline="BEI Suspensi Saham BNUS",
            tags=("SUSPENSI/UMA",),
            quotes=reg_quotes,
            articles=(
                ArticleStatementInput(
                    sitemap_id=6,
                    source="KONTAN",
                    text="Hingga berita ini diturunkan, Corporate Secretary PT Bank Nusantara Tbk belum memberikan tanggapan resmi.",
                    published_at=BASE_TIME + timedelta(hours=3.0),
                ),
            ),
            as_of=BASE_TIME + timedelta(hours=5.0),
        )
        res_no_comment = compute_event_voice_balance(ev_no_comment)
        assert res_no_comment.self_quote_count == 0
        assert res_no_comment.silence_gap_triggered is True

    def test_former_officer_does_not_suppress_silence_gap(self):
        former_quote = QuoteVoiceInput(
            sitemap_id=4,
            source="TEMPO",
            speaker_entity_id=601,
            speaker_org_id=10,
            speaker_org_name="PT Bank Nusantara Tbk",
            speaker_role="mantan Direktur Utama PT Bank Nusantara Tbk",
            is_former_speaker=True,
            is_corsec_or_spokesperson=False,
            is_canonical_quote=True,
            quote_text="Tata kelola risiko di perusahaan tersebut memang sudah lama bermasalah.",
            published_at=BASE_TIME + timedelta(hours=2.0),
        )
        ev = EventVoiceInput(
            event_id=107,
            target_entity_id=10,
            target_entity_name="PT Bank Nusantara Tbk",
            is_watched=True,
            headline="BEI Suspensi Saham Bank Nusantara",
            tags=("SUSPENSI/UMA",),
            quotes=(
                _reg_quote(1, "KOMPAS", 0.0, speaker_entity_id=901),
                _reg_quote(2, "DETIK", 1.0, speaker_entity_id=902),
                former_quote,
            ),
            as_of=BASE_TIME + timedelta(hours=5.0),
        )
        res = compute_event_voice_balance(ev)
        assert res.self_quote_count == 0
        assert res.regulator_quote_count == 2
        assert res.external_quote_count == 1
        assert res.independent_portal_count == 3
        assert res.silence_gap_triggered is True

    def test_same_conglomerate_portals_collapse_via_media_groups(self):
        # DETIK, CNN, CNBC all belong to CT Corp -> independent_portal_count == 1 (< 3)
        ev_ct = EventVoiceInput(
            event_id=108,
            target_entity_id=10,
            target_entity_name="PT Bank Nusantara Tbk",
            is_watched=True,
            headline="BEI Suspensi Saham Bank Nusantara",
            tags=("SUSPENSI/UMA",),
            quotes=(
                _reg_quote(1, "DETIK", 0.0, speaker_entity_id=901),
                _reg_quote(2, "CNN", 1.0, speaker_entity_id=902),
                _reg_quote(3, "CNBC", 2.0, speaker_entity_id=903),
            ),
            as_of=BASE_TIME + timedelta(hours=5.0),
        )
        res_ct = compute_event_voice_balance(ev_ct)
        assert res_ct.regulator_quote_count == 3
        assert res_ct.independent_portal_count == 1
        assert res_ct.silence_gap_triggered is False

        # INEWS, SINDONEWS, OKEZONE all belong to MNC -> independent_portal_count == 1 (< 3)
        ev_mnc = EventVoiceInput(
            event_id=109,
            target_entity_id=10,
            target_entity_name="PT Bank Nusantara Tbk",
            is_watched=True,
            headline="BEI Suspensi Saham Bank Nusantara",
            tags=("SUSPENSI/UMA",),
            quotes=(
                _reg_quote(1, "INEWS", 0.0, speaker_entity_id=901),
                _reg_quote(2, "SINDONEWS", 1.0, speaker_entity_id=902),
                _reg_quote(3, "OKEZONE", 2.0, speaker_entity_id=903),
            ),
            as_of=BASE_TIME + timedelta(hours=5.0),
        )
        res_mnc = compute_event_voice_balance(ev_mnc)
        assert res_mnc.independent_portal_count == 1
        assert res_mnc.silence_gap_triggered is False

    def test_under_4h_window_unwatched_and_echoed_non_canonical_quotes_do_not_trigger(self):
        base_quotes = (
            _reg_quote(1, "KOMPAS", 0.0, speaker_entity_id=901),
            _reg_quote(2, "DETIK", 1.0, speaker_entity_id=902),
            _reg_quote(3, "TEMPO", 2.0, speaker_entity_id=903),
        )
        # < 4h window
        ev_short = EventVoiceInput(
            event_id=110,
            target_entity_id=10,
            target_entity_name="PT Bank Nusantara Tbk",
            is_watched=True,
            headline="BEI Suspensi Saham Bank Nusantara",
            tags=("SUSPENSI/UMA",),
            quotes=base_quotes,
            as_of=BASE_TIME + timedelta(hours=3.5),
        )
        assert compute_event_voice_balance(ev_short).silence_gap_triggered is False

        # Unwatched issuer
        ev_unwatched = EventVoiceInput(
            event_id=111,
            target_entity_id=10,
            target_entity_name="PT Bank Nusantara Tbk",
            is_watched=False,
            headline="BEI Suspensi Saham Bank Nusantara",
            tags=("SUSPENSI/UMA",),
            quotes=base_quotes,
            as_of=BASE_TIME + timedelta(hours=5.0),
        )
        assert compute_event_voice_balance(ev_unwatched).silence_gap_triggered is False

        # Echoed non-canonical quotes collapse to 1 canonical quote (< 3)
        ev_echoed = EventVoiceInput(
            event_id=112,
            target_entity_id=10,
            target_entity_name="PT Bank Nusantara Tbk",
            is_watched=True,
            headline="BEI Suspensi Saham Bank Nusantara",
            tags=("SUSPENSI/UMA",),
            quotes=(
                _reg_quote(1, "KOMPAS", 0.0, speaker_entity_id=901, is_canonical=True),
                _reg_quote(2, "DETIK", 1.0, speaker_entity_id=901, is_canonical=False),
                _reg_quote(3, "TEMPO", 2.0, speaker_entity_id=901, is_canonical=False),
            ),
            as_of=BASE_TIME + timedelta(hours=5.0),
        )
        res_echoed = compute_event_voice_balance(ev_echoed)
        assert res_echoed.regulator_quote_count == 1
        assert res_echoed.silence_gap_triggered is False


class TestAC3ReplayPreflightFailClosed:
    """AC3: replay_silence_gap.py must fail closed when < 14 days of post-SYS-319 role_text exist."""

    def test_preflight_fails_closed_below_min_role_days_and_passes_at_threshold(self):
        no_col = evaluate_role_text_preflight(
            has_role_text=False,
            distinct_role_days=0,
            non_null_rows=0,
            min_role_days=14,
        )
        assert no_col.ready is False
        assert no_col.status == "HELD"

        too_few = evaluate_role_text_preflight(
            has_role_text=True,
            distinct_role_days=13,
            non_null_rows=500,
            min_role_days=14,
        )
        assert too_few.ready is False
        assert too_few.status == "HELD"

        ready = evaluate_role_text_preflight(
            has_role_text=True,
            distinct_role_days=14,
            non_null_rows=1200,
            min_role_days=14,
        )
        assert ready.ready is True
        assert ready.status == "READY"

"""Focused unit tests for newscrawler.core.market_strip (SYS-310 #665)."""
from datetime import date

import newscrawler.core.newsletter_edition as ne
import newscrawler.core.newsletter_generator as ng
from newscrawler.core.market_strip import (
    build_market_strip,
    classify_benchmark,
    filter_berita_utama_candidates,
)
from newscrawler.core.newsletter_schema import MarketTicker
from newscrawler.core.price_source import Bar, FakePriceSource
from newscrawler.core.story_summary import StorySummary

D = date(2026, 12, 16)


def _mk_story(judul: str, inti: str, *, source_text: str = "", posted_at: int = 20261216, portals: int = 5) -> ng.Story:
    src = source_text or f"{judul}. {inti}"
    summary = StorySummary(judul=judul, inti=inti, poin=[], mengapa_penting="", sekilas=inti, terkait=[0], tidak_terkait=[])
    arts = [{"sitemap_id": 1, "source": "KONTAN", "headline": judul, "link": "http://x/1", "posted_at": posted_at, "l1_text": src}]
    return ng.Story(
        summary=summary,
        outlets=[f"S{i}" for i in range(portals)],
        headline=judul,
        links=[{"source": "KONTAN", "link": "http://x/1", "headline": judul}],
        source_text=src,
        articles=arts,
        related=arts,
    )


def test_classify_benchmark_distinguishes_wraps_from_substantive_news():
    assert classify_benchmark(_mk_story("IHSG menguat 0,5% ke 7.300", "IHSG ditutup di 7.300.")) == "IHSG"
    assert classify_benchmark(_mk_story("Rupiah melemah ke Rp16.200", "Rupiah ditutup Rp16.200.")) == "USD/IDR"
    assert classify_benchmark(_mk_story("Harga emas Antam naik Rp10.000", "Emas Antam Rp1.500.000.")) == "EMAS_ANTAM"
    assert classify_benchmark(_mk_story("Minyak WTI turun 1% ke US$72,50", "Harga WTI US$72,50.")) == "MINYAK"
    assert classify_benchmark(_mk_story("BI tahan suku bunga 6,00%", "Bank Indonesia tahan BI Rate.")) is None


def test_ungrounded_numbers_are_rejected():
    hallucinated = _mk_story(
        "IHSG ditutup menguat 1,50% ke level 7.999,99",
        "IHSG naik 1,50% ke 7.999,99.",
        source_text="IHSG ditutup menguat 0,50% ke level 7.300,00 pada Rabu (16/12).",
    )
    strip = build_market_strip([{"topic": "markets", "clusters": [hallucinated]}], D)
    assert strip == []


def test_stale_textual_date_is_dropped_even_with_today_posted_at():
    stale_text = _mk_story(
        "Harga minyak Brent naik 2,10% ke US$80,50 per barel",
        "Harga minyak Brent naik 2,10% ke US$80,50 per barel pada Selasa (15/12).",
        posted_at=20261216,
        portals=15,
    )
    fresh = _mk_story(
        "Harga minyak WTI turun 0,90% ke US$74,20 per barel",
        "Harga minyak WTI turun 0,90% ke US$74,20 per barel pada Rabu (16/12).",
        posted_at=20261216,
        portals=6,
    )
    strip = build_market_strip([{"topic": "commodities_energy", "clusters": [stale_text, fresh]}], D)
    assert len(strip) == 1
    assert strip[0].symbol == "MINYAK"
    assert strip[0].label == "Minyak WTI"
    assert "74,20" in strip[0].value


def test_lake_price_source_mismatch_and_error_degrade_gracefully():
    ihsg = _mk_story("IHSG menguat 0,50% ke level 7.320,45", "IHSG ditutup di 7.320,45 pada Rabu (16/12).")
    sections = [{"topic": "markets", "clusters": [ihsg]}]

    mismatch_src = FakePriceSource(stocks={}, index=[Bar(D, open=6000.0, close=6100.0, volume=100.0)])
    strip_mismatch = build_market_strip(sections, D, price_source=mismatch_src)
    assert len(strip_mismatch) == 1
    assert strip_mismatch[0].verified_by_lake is False

    class BrokenLake:
        def index_bars(self, start, end):
            raise RuntimeError("corrupt parquet")

    strip_broken = build_market_strip(sections, D, price_source=BrokenLake())
    assert len(strip_broken) == 1
    assert strip_broken[0].verified_by_lake is False


def test_filter_berita_utama_candidates_fallback_when_only_benchmarks_exist():
    ihsg = _mk_story("IHSG menguat 0,50% ke level 7.320,45", "IHSG ditutup di 7.320,45.")
    cands = [ne.Candidate(1, "markets", ihsg)]
    strip = [MarketTicker(symbol="IHSG", label="IHSG", value="7.320,45", change="0,50%", change_pct=0.5, direction="up")]
    # When excluding benchmarks would leave zero summarized candidates, fall back to keeping them
    assert filter_berita_utama_candidates(cands, strip) == cands

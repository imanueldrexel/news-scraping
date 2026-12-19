"""SYS-310 (#665): Canonical Smart-Brevity EditionDoc schema & unified Papan Pasar strip."""
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

import newscrawler.core.newsletter_copy as copy
import newscrawler.core.newsletter_edition as ne
import newscrawler.core.newsletter_generator as ng
from newscrawler.core.price_source import Bar, FakePriceSource
from newscrawler.core.source_check import unsupported_number
from newscrawler.core.story_summary import StorySummary

D = date(2026, 12, 16)
D_INT = 20261216
PREV_INT = 20261215


def _story(
    judul: str,
    inti: str,
    portals: int,
    *,
    sid: int,
    posted_at: int = D_INT,
    source_text: str = "",
    sekilas: str = "",
    slug: str = "story",
) -> ng.Story:
    text = source_text or f"{judul}. {inti}"
    summary = StorySummary(
        judul=judul,
        inti=inti,
        poin=[],
        mengapa_penting="",
        sekilas=sekilas or inti,
        terkait=[0],
        tidak_terkait=[],
    )
    articles = [
        {
            "sitemap_id": sid,
            "source": "KONTAN",
            "headline": judul,
            "link": f"http://kontan.example/{slug}",
            "posted_at": posted_at,
            "l1_text": text,
        }
    ]
    return ng.Story(
        summary=summary,
        outlets=[f"S{k}" for k in range(portals)],
        headline=judul,
        links=[{"source": "KONTAN", "link": f"http://kontan.example/{slug}", "headline": judul}],
        source_text=text,
        articles=articles,
        related=articles,
    )


def _benchmark_sections(ihsg_pct: str = "0,85%", ihsg_verb: str = "menguat", ihsg_level: str = "7.320,45"):
    ihsg = _story(
        f"IHSG ditutup {ihsg_verb} {ihsg_pct} ke level {ihsg_level}",
        f"IHSG ditutup {ihsg_verb} {ihsg_pct} ke level {ihsg_level} pada Rabu (16/12).",
        18,
        sid=101,
        slug="ihsg",
    )
    rupiah = _story(
        "Rupiah melemah 0,42% ke Rp16.250 per dolar AS",
        "Nilai tukar rupiah melemah 0,42% ke posisi Rp16.250 per dolar AS pada Rabu (16/12).",
        17,
        sid=102,
        slug="rupiah",
    )
    emas = _story(
        "Harga emas Antam naik Rp15.000 menjadi Rp1.520.000 per gram",
        "Harga emas batangan Antam naik Rp15.000 menjadi Rp1.520.000 per gram pada Rabu (16/12).",
        16,
        sid=103,
        slug="emas-antam",
    )
    brent_today = _story(
        "Harga minyak Brent turun 1,20% ke US$78,40 per barel",
        "Harga minyak mentah Brent turun 1,20% ke US$78,40 per barel pada Rabu (16/12).",
        11,
        sid=104,
        posted_at=D_INT,
        slug="brent-today",
    )
    brent_stale = _story(
        "Harga minyak Brent melonjak 2,50% ke US$81,10 per barel",
        "Harga minyak mentah Brent melonjak 2,50% ke US$81,10 per barel pada Selasa (15/12).",
        19,
        sid=105,
        posted_at=PREV_INT,
        slug="brent-stale",
    )
    sections = [
        {"topic": "markets", "clusters": [ihsg, rupiah]},
        {"topic": "commodities_energy", "clusters": [brent_stale, emas, brent_today]},
    ]
    return sections, {
        "IHSG": ihsg,
        "USD/IDR": rupiah,
        "EMAS_ANTAM": emas,
        "MINYAK": brent_today,
        "STALE_BRENT": brent_stale,
    }


def _substantive_sections():
    return [
        {
            "topic": "macro_policy",
            "clusters": [
                _story("BI tahan suku bunga acuan 6,00%", "Bank Indonesia mempertahankan BI Rate di 6,00%.", 10, sid=201, slug="bi"),
                _story("Kemenkeu terbitkan SBN ritel Rp25 triliun", "Kemenkeu menargetkan penjualan SBN ritel Rp25 triliun.", 8, sid=202, slug="sbn"),
            ],
        },
        {
            "topic": "corporate",
            "clusters": [
                _story("Adaro ekspansi smelter aluminium Rp12 triliun", "Adaro menganggarkan Rp12 triliun untuk smelter baru.", 12, sid=203, slug="adro"),
                _story("Telkom tambah kapasitas pusat data 40 MW", "Telkom memperluas pusat data sebesar 40 MW tahun ini.", 9, sid=204, slug="tlkm"),
            ],
        },
        {
            "topic": "politics_government",
            "clusters": [
                _story("DPR sahkan revisi UU BUMN dalam paripurna", "DPR menyetujui revisi UU BUMN bersama pemerintah.", 9, sid=205, slug="uu-bumn"),
                _story("Presiden resmikan proyek tanggul laut utara", "Presiden meresmikan pembangunan tanggul laut tahap pertama.", 7, sid=206, slug="tanggul"),
            ],
        },
        {
            "topic": "international",
            "clusters": [
                _story("The Fed beri sinyal tahan suku bunga AS", "Pejabat The Fed mengisyaratkan suku bunga tetap stabil.", 8, sid=207, slug="fed"),
            ],
        },
        {
            "topic": "tech_science",
            "clusters": [
                _story("Komdigi atur registrasi kartu SIM biometrik", "Komdigi menerbitkan aturan registrasi biometrik operator.", 7, sid=208, slug="sim"),
            ],
        },
    ]


def test_ac1_market_strip_consolidates_four_benchmarks_drops_stale_and_grounds_figures():
    from newscrawler.core.market_strip import build_market_strip
    from newscrawler.core.newsletter_schema import MarketTicker

    sections, clusters = _benchmark_sections()
    strip = build_market_strip(sections, D)

    assert len(strip) == 4
    assert all(isinstance(t, MarketTicker) for t in strip)
    assert [t.symbol for t in strip] == ["IHSG", "USD/IDR", "EMAS_ANTAM", "MINYAK"]

    by_sym = {t.symbol: t for t in strip}
    assert "7.320,45" in by_sym["IHSG"].value and by_sym["IHSG"].direction == "up"
    assert "16.250" in by_sym["USD/IDR"].value and by_sym["USD/IDR"].direction == "down"
    assert "1.520.000" in by_sym["EMAS_ANTAM"].value and by_sym["EMAS_ANTAM"].direction == "up"
    assert "78,40" in by_sym["MINYAK"].value and "81,10" not in by_sym["MINYAK"].value
    assert by_sym["MINYAK"].direction == "down"

    for sym, ticker in by_sym.items():
        src = clusters[sym].source_text
        assert unsupported_number(ticker.value, src) is None, f"{sym} value not grounded: {ticker.value}"
        if ticker.change:
            assert unsupported_number(ticker.change, src) is None, f"{sym} change not grounded: {ticker.change}"


def test_ac1_market_strip_lake_price_source_verification():
    from newscrawler.core.market_strip import build_market_strip

    sections, clusters = _benchmark_sections()
    price_source = FakePriceSource(
        stocks={},
        index=[
            Bar(date(2026, 12, 15), open=7240.0, close=7258.75, volume=1_000_000.0),
            Bar(date(2026, 12, 16), open=7265.0, close=7320.45, volume=1_200_000.0),
        ],
    )
    strip = build_market_strip(sections, D, price_source=price_source)
    by_sym = {t.symbol: t for t in strip}
    assert by_sym["IHSG"].verified_by_lake is True
    assert unsupported_number(by_sym["IHSG"].value, clusters["IHSG"].source_text) is None


def test_ac2_edition_doc_roundtrip_writes_json_and_preserves_sys135(tmp_path):
    from newscrawler.core.newsletter_schema import (
        EditionDoc,
        LeadStory,
        MarketTicker,
        QuickHit,
        SourceRef,
        TimelinePoint,
        from_json,
        to_json,
    )

    assert all(
        cls is not None
        for cls in (EditionDoc, LeadStory, MarketTicker, QuickHit, SourceRef, TimelinePoint)
    )

    bench_sections, _ = _benchmark_sections()
    sections = bench_sections + _substantive_sections()
    group = frozenset({"holder", "adro", "aadi", "mdka"})
    tickers = {"adro": "ADRO", "aadi": "AADI", "mdka": "MDKA"}
    group_news = ne.GroupNews(
        named={203: {"adro"}},
        groups=[group],
        week={"adro": 20, "mdka": 9, "aadi": 4},
        tickers=tickers,
    )

    edition = ne.build(None, sections, D, 40, 10, group_news=group_news)
    assert edition is not None
    assert isinstance(edition.doc, EditionDoc)
    assert edition.doc == EditionDoc.from_json(edition.doc.to_json())
    assert edition.doc == from_json(to_json(edition.doc))
    assert [t.symbol for t in edition.doc.market_strip] == ["IHSG", "USD/IDR", "EMAS_ANTAM", "MINYAK"]

    stats = edition.stats()
    adro_stories = [s for s in stats["stories"] if "Adaro" in s["judul"]]
    assert adro_stories and adro_stories[0]["terkait_tickers"] == ["MDKA", "AADI"]
    assert f"**{copy.GROUP_TERKAIT}** MDKA, AADI" in edition.markdown

    # Verify NewsletterGenerator._write_edition writes digests/YYYY-MM-DD-edition.json alongside -ringkas.md
    ds = MagicMock()
    ds.get_group_news_rows.return_value = {
        "edges": [
            ("holder", "adro", 35.0, "controller"),
            ("holder", "mdka", 35.0, "controller"),
            ("holder", "aadi", 35.0, "controller"),
        ],
        "tickers": tickers,
        "mentions": [(203, "adro"), (901, "mdka"), (902, "mdka"), (903, "aadi")],
    }
    ds.get_recent_editions.return_value = []
    gen = ng.NewsletterGenerator(ds, summarizer=None, embed_documents=lambda t: [[0.0, 1.0]] * len(t))
    articles = [a for s in sections for c in s["clusters"] for a in c.articles]
    plan = ng.DayPlan(date=D, articles=articles, vectors=[], sections=sections, stats=ng.SummaryStats())
    digest_path = str(tmp_path / "2026-12-16.md")

    ed_stats, ed_path, ed_obj = gen._write_edition(plan, digest_path)
    json_path = tmp_path / "2026-12-16-edition.json"
    assert ed_path == str(tmp_path / "2026-12-16-ringkas.md")
    assert Path(ed_path).exists()
    assert json_path.exists()
    assert from_json(json_path.read_text(encoding="utf-8")) == ed_obj.doc
    assert any(s.get("terkait_tickers") == ["MDKA", "AADI"] for s in ed_stats["stories"])


def test_ac3_routine_benchmark_wraps_excluded_from_berita_utama():
    from newscrawler.core.market_strip import build_market_strip

    bench_sections, clusters = _benchmark_sections(ihsg_pct="0,85%", ihsg_verb="menguat", ihsg_level="7.320,45")
    sections = bench_sections + _substantive_sections()
    strip = build_market_strip(sections, D)
    cands = ne.candidates(sections)
    by_id = {c.id: c for c in cands}

    choice, _, _ = ne.choose(None, cands, D, market_strip=strip)
    picked_clusters = [by_id[cid].cluster for cid in choice.utama]

    assert clusters["IHSG"] not in picked_clusters
    assert clusters["USD/IDR"] not in picked_clusters
    assert clusters["EMAS_ANTAM"] not in picked_clusters
    assert len(choice.utama) >= 5


def test_ac3_outsized_ihsg_move_elevated_as_single_market_lead():
    from newscrawler.core.market_strip import build_market_strip

    bench_sections, clusters = _benchmark_sections(ihsg_pct="2,45%", ihsg_verb="anjlok", ihsg_level="7.110,20")
    ihsg_extra = _story(
        "IHSG merosot 2,45% ke 7.110,20, saham perbankan tertekan",
        "IHSG turun tajam 2,45% ke 7.110,20 pada Rabu (16/12) seiring aksi jual asing.",
        15,
        sid=109,
        slug="ihsg-extra",
    )
    bench_sections[0]["clusters"].append(ihsg_extra)
    sections = bench_sections + _substantive_sections()
    strip = build_market_strip(sections, D)
    cands = ne.candidates(sections)
    by_id = {c.id: c for c in cands}

    choice, _, _ = ne.choose(None, cands, D, market_strip=strip)
    picked_clusters = [by_id[cid].cluster for cid in choice.utama]

    ihsg_picked = [c for c in picked_clusters if c in (clusters["IHSG"], ihsg_extra)]
    assert len(ihsg_picked) == 1, "outsized IHSG move (>= 2%) should elevate at most one consolidated market lead"
    assert clusters["USD/IDR"] not in picked_clusters
    assert clusters["EMAS_ANTAM"] not in picked_clusters


def test_ac4_v1_format_byte_compatible_and_v2_renders_market_strip(monkeypatch):
    sections = _substantive_sections()
    monkeypatch.setenv("NEWSLETTER_FORMAT", "v1")
    ed_v1 = ne.build(None, sections, D, 40, 10)
    assert ed_v1 is not None

    cands = ed_v1.trace["candidates"]
    choice = ed_v1.trace["choice"]
    sekilas = ed_v1.trace["kept"]
    expected_v1 = ne._markdown(
        {c.id: c for c in cands},
        choice,
        sekilas,
        ed_v1.unsummarized,
        D,
        40,
        10,
        sum(len(s["clusters"]) for s in sections),
    )
    assert ed_v1.markdown.encode("utf-8") == expected_v1.encode("utf-8")
    assert "## Papan Pasar" not in ed_v1.markdown

    # v2 format renders Papan Pasar strip from EditionDoc
    bench_sections, _ = _benchmark_sections()
    v2_sections = bench_sections + _substantive_sections()
    monkeypatch.setenv("NEWSLETTER_FORMAT", "v2")
    ed_v2 = ne.build(None, v2_sections, D, 40, 10)
    assert ed_v2 is not None
    assert "## Papan Pasar" in ed_v2.markdown
    assert "7.320,45" in ed_v2.markdown
    assert "16.250" in ed_v2.markdown
    assert "1.520.000" in ed_v2.markdown
    assert "78,40" in ed_v2.markdown

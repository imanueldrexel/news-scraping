"""SYS-313 (#670): Fix Papan Pasar market_strip factual extraction bugs and replay_newsletter_v2 CLI + cost metering."""
import json
from datetime import date
from unittest.mock import MagicMock

import newscrawler.core.newsletter_generator as ng
from newscrawler.core import peak_hours
from newscrawler.core.market_strip import build_market_strip, classify_benchmark
from newscrawler.core.story_summary import StorySummary
from newscrawler.core.summarizer import Reply


def _cluster(
    judul: str,
    inti: str,
    portals: int = 5,
    *,
    headline: str = "",
    sekilas: str = "",
    source_text: str = "",
    posted_at: int = 20261213,
    sid: int = 1,
    slug: str = "story",
) -> ng.Story:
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
            "sitemap_id": sid,
            "source": "KONTAN",
            "headline": h,
            "link": f"https://kontan.example/{slug}",
            "posted_at": posted_at,
            "l1_text": src,
        }
    ]
    return ng.Story(
        summary=summary,
        outlets=[f"S{k}" for k in range(portals)],
        headline=h,
        links=[{"source": "KONTAN", "link": f"https://kontan.example/{slug}", "headline": h}],
        source_text=src,
        articles=articles,
        related=articles,
    )


class TestAC1NonDailyPercentRejected:
    def test_ac1_ihsg_ytd_percent_not_emitted_as_daily_move(self):
        # Verbatim 2026-12-13 IHSG cluster that erroneously emitted: IHSG: 5.194,49 ▼ (39,93%)
        ihsg_ytd = _cluster(
            judul="IHSG anjlok 39,93% sepanjang 2026 ke level 5.194,49",
            headline="Window Dressing Berpeluang Terjadi, Pasar Tunggu Putusan BI dan Reformasi BEI",
            inti="IHSG ditutup di level 5.194,49, anjlok 3.452,45 poin atau 39,93 persen dari posisi awal tahun di 8.646,94.",
            sekilas="IHSG turun 3.452,45 poin atau 39,93% sejak awal 2026.",
            posted_at=20261213,
            portals=4,
            sid=101,
            slug="ihsg-ytd",
        )
        strip = build_market_strip([{"topic": "markets", "clusters": [ihsg_ytd]}], date(2026, 12, 13))
        ihsg = next((t for t in strip if t.symbol == "IHSG"), None)
        if ihsg is not None:
            assert "39,93" not in ihsg.change
            assert ihsg.change_pct is None or abs(ihsg.change_pct) < 30.0

    def test_ac1_ihsg_weekly_yoy_mom_percent_rejected(self):
        ihsg_weekly = _cluster(
            judul="IHSG terkoreksi 4% sepekan ke level 5.194,49",
            inti="IHSG turun 4% pekan ini ke level 5.194,49 dan kapitalisasi pasar susut.",
            posted_at=20261213,
            portals=3,
            sid=102,
            slug="ihsg-weekly",
        )
        strip_w = build_market_strip([{"topic": "markets", "clusters": [ihsg_weekly]}], date(2026, 12, 13))
        ihsg_w = next((t for t in strip_w if t.symbol == "IHSG"), None)
        if ihsg_w is not None:
            assert "4%" not in ihsg_w.change
            assert ihsg_w.change_pct is None

        ihsg_yoy = _cluster(
            judul="IHSG naik 12,5% secara tahunan (YoY) di level 5.194,49",
            inti="IHSG menguat 12,5% secara tahunan atau YoY di level 5.194,49.",
            posted_at=20261213,
            portals=3,
            sid=103,
            slug="ihsg-yoy",
        )
        strip_y = build_market_strip([{"topic": "markets", "clusters": [ihsg_yoy]}], date(2026, 12, 13))
        ihsg_y = next((t for t in strip_y if t.symbol == "IHSG"), None)
        if ihsg_y is not None:
            assert "12,5" not in ihsg_y.change
            assert ihsg_y.change_pct is None

    def test_ac1_daily_ihsg_percent_still_extracted(self):
        # Verbatim 2026-12-15 IHSG cluster (spot close in judul/inti; source_text contains analyst forecast)
        ihsg_daily = _cluster(
            judul="IHSG ditutup melemah 0,97 persen ke level 5.120,50",
            headline="IHSG Dibayangi Tekanan Global, Rawan Jebol Level Ini",
            inti="IHSG ditutup melemah 50,00 poin atau 0,97 persen ke posisi 5.120,50 pada Selasa (15/12/2026).",
            sekilas="IHSG melemah 0,97 persen ke 5.120,50 pada Selasa (15/12/2026).",
            source_text=(
                "IHSG ditutup melemah 50,00 poin atau 0,97 persen ke posisi 5.120,50 pada Selasa (15/12/2026). "
                "Mirae Asset Sekuritas memprediksi IHSG berpotensi menguji level support 5.159."
            ),
            posted_at=20261215,
            portals=19,
            sid=104,
            slug="ihsg-daily",
        )
        strip = build_market_strip([{"topic": "markets", "clusters": [ihsg_daily]}], date(2026, 12, 15))
        ihsg = next((t for t in strip if t.symbol == "IHSG"), None)
        assert ihsg is not None
        assert "5.120,50" in ihsg.value
        assert "0,97" in ihsg.change
        assert ihsg.direction == "down"
        assert ihsg.change_pct == -0.97


class TestAC2ForecastsRejected:
    def test_ac2_usd_idr_forecast_loses_to_actual_spot(self):
        # Verbatim 2026-12-13 forecast cluster vs actual spot cluster
        rupiah_forecast = _cluster(
            judul="Rupiah Akhir Tahun Diproyeksikan Tembus Rp 18.650",
            headline="Rupiah Terus Melemah, Dosen UGM Wanti-wanti 3 Bulan Pertama Tahun 2027",
            inti="Rupiah diproyeksikan tertekan hingga Rp18.600-Rp18.650 per dolar AS pada akhir 2026 menurut pengamat.",
            sekilas="Rupiah diproyeksikan menembus Rp18.650 per dolar AS pada akhir 2026.",
            posted_at=20261213,
            portals=10,
            sid=201,
            slug="rupiah-forecast",
        )
        rupiah_spot = _cluster(
            judul="Nilai tukar rupiah ditutup di Rp18.408 per dolar AS",
            inti="Nilai tukar rupiah di pasar spot ditutup di posisi Rp18.408 per dolar AS.",
            posted_at=20261213,
            portals=4,
            sid=202,
            slug="rupiah-spot",
        )
        strip = build_market_strip(
            [{"topic": "markets", "clusters": [rupiah_forecast, rupiah_spot]}],
            date(2026, 12, 13),
        )
        usd = next((t for t in strip if t.symbol == "USD/IDR"), None)
        assert usd is not None
        assert "18.408" in usd.value
        assert "18.650" not in usd.value

    def test_ac2_usd_idr_and_oil_forecasts_only_omitted(self):
        # Verbatim 2026-12-13 forecast-only clusters for USD/IDR and Brent
        rupiah_forecast = _cluster(
            judul="Rupiah berpotensi tembus Rp18.650 per dolar AS akhir 2026",
            headline="Rupiah Akhir Tahun Diproyeksikan Tembus Rp 18.650",
            inti="Rupiah diproyeksikan tertekan hingga Rp18.650 per dolar AS pada akhir 2026.",
            posted_at=20261213,
            portals=3,
            sid=203,
            slug="rupiah-fc-only",
        )
        oil_forecast = _cluster(
            judul="Harga minyak 2027 diproyeksi bertahan di atas rata-rata historis",
            headline="Harga Minyak Diprediksi Bertahan US$ 80 per Barel, APBN 2027 Berpotensi Tertekan",
            inti="Harga minyak dunia pada 2027 diproyeksi bertahan di kisaran US$ 80 per barel, APBN 2027 berpotensi tertekan.",
            sekilas="Minyak diproyeksi bertahan US$ 80 per barel pada 2027.",
            source_text=(
                "Harga Minyak Diprediksi Bertahan US$ 80 per Barel, APBN 2027 Berpotensi Tertekan. "
                "Sementara itu minyak WTI sempat turun 5,75%."
            ),
            posted_at=20261213,
            portals=2,
            sid=204,
            slug="oil-fc-only",
        )
        sections = [
            {"topic": "markets", "clusters": [rupiah_forecast]},
            {"topic": "commodities_energy", "clusters": [oil_forecast]},
        ]
        strip = build_market_strip(sections, date(2026, 12, 13))
        syms = {t.symbol for t in strip}
        assert "USD/IDR" not in syms
        assert "MINYAK" not in syms


class TestAC3MonthlyICPExcluded:
    def test_ac3_icp_monthly_average_excluded_from_spot_minyak(self):
        # Verbatim 2026-12-14 ICP cluster that erroneously emitted: Minyak: US$95,11 per barel ▼ (18,88%)
        icp = _cluster(
            judul="Harga minyak mentah Indonesia turun 18,88% jadi US$95,11 per barel",
            headline="Harga Minyak Mentah Indonesia (ICP) Turun 18,88% pada November 2026, Ini Pemicunya",
            inti="Kementerian ESDM menetapkan rata-rata ICP November 2026 sebesar US$95,11 per barel, turun 18,88% dari Oktober 2026.",
            sekilas="ICP November 2026 turun ke US$95,11 per barel dari US$117,24 per barel.",
            posted_at=20261214,
            portals=8,
            sid=301,
            slug="icp-nov",
        )
        assert classify_benchmark(icp) is None
        strip = build_market_strip([{"topic": "commodities_energy", "clusters": [icp]}], date(2026, 12, 14))
        assert all(t.symbol != "MINYAK" for t in strip)


class TestAC4ClauseScopedBenchmarkAndDirection:
    def test_ac4_brent_does_not_inherit_wti_percent_or_flat_headline_direction(self):
        # Verbatim 2026-12-15 Brent/WTI cluster that erroneously emitted: Minyak Brent: US$84,78 per barel • (0,4%)
        brent_wti = _cluster(
            judul="Harga minyak stabil di dekat level terendah empat bulan",
            headline="Harga Minyak Stabil, Dekati Level Terendah dalam 4 Bulan di Tengah Surplus Minyak",
            inti=(
                "Harga minyak mentah Brent ditutup naik tipis 1 sen menjadi US$ 84,78 per barel. "
                "Sementara itu, harga minyak mentah WTI menguat 32 sen (0,4%) menjadi US$ 77,52 per barel."
            ),
            sekilas="Brent naik tipis ke US$84,78, WTI ke US$77,52.",
            source_text=(
                "Harga Minyak Stabil, Dekati Level Terendah dalam 4 Bulan. "
                "Harga minyak mentah Brent ditutup naik tipis 1 sen menjadi US$ 84,78 per barel. "
                "Sementara itu, harga minyak mentah WTI menguat 32 sen (0,4%) menjadi US$ 77,52 per barel."
            ),
            posted_at=20261215,
            portals=7,
            sid=401,
            slug="brent-wti-15",
        )
        strip = build_market_strip([{"topic": "commodities_energy", "clusters": [brent_wti]}], date(2026, 12, 15))
        oil = next((t for t in strip if t.symbol == "MINYAK"), None)
        assert oil is not None
        assert oil.label == "Minyak Brent"
        assert "84,78" in oil.value
        assert "0,4" not in oil.change
        assert oil.direction == "up"

    def test_ac4_flat_direction_never_paired_with_nonzero_percent(self):
        brent_flat_wti_down = _cluster(
            judul="Harga minyak Brent bertahan di US$ 84,78 per barel",
            inti=(
                "Harga minyak Brent bertahan di US$ 84,78 per barel. "
                "Sedangkan minyak mentah WTI anjlok 5,75% menjadi US$ 77,52 per barel."
            ),
            posted_at=20261215,
            portals=5,
            sid=402,
            slug="brent-flat-wti-down",
        )
        strip = build_market_strip(
            [{"topic": "commodities_energy", "clusters": [brent_flat_wti_down]}],
            date(2026, 12, 15),
        )
        oil = next((t for t in strip if t.symbol == "MINYAK"), None)
        assert oil is not None
        assert "84,78" in oil.value
        assert oil.direction == "flat"
        assert "5,75" not in oil.change
        assert oil.change == ""


class TestAC5ReplayNewsletterV2CliAndCostMetering:
    def test_ac5_replay_cli_uses_private_summarizer_and_meters_tokens_and_cost(self, tmp_path, monkeypatch, capsys):
        import scripts.experiments.replay_newsletter_v2 as rnv2
        import newscrawler.infrastructure.network.clients.sqlalchemy_client as sa_mod
        import preview_newsletter as pn_mod

        monkeypatch.setattr(peak_hours, "is_peak", lambda now=None: False)

        # Stub summarizer with realistic Reply token counts (no live LLM calls)
        class _MeterableStubSummarizer:
            name = "deepseek-v4-flash"
            priced = True

            def __init__(self):
                self.calls = 0

            def complete(self, prompt: str) -> Reply:
                self.calls += 1
                if "KANDIDAT" in prompt:
                    payload = {
                        "duplikat": [],
                        "hook": "Pasar domestik mencermati kebijakan fiskal dan suku bunga hari ini.",
                        "stat_of_day": "Bank Indonesia menahan suku bunga acuan di level 6,00%.",
                        "utama": [1, 2, 3],
                        "ringkas_60_detik": [
                            {"id": 1, "kalimat": "Bank Indonesia menahan suku bunga acuan di level 6,00%."},
                            {"id": 2, "kalimat": "Kemenkeu menerbitkan SBN ritel senilai Rp25 triliun."},
                            {"id": 3, "kalimat": "Adaro menyiapkan Rp12 triliun untuk smelter aluminium."},
                        ],
                    }
                    return Reply(text=json.dumps(payload, ensure_ascii=False), input_tokens=800, output_tokens=200)
                return Reply(text="ok", input_tokens=1200, output_tokens=300)

            def summarize(self, prompt: str) -> str:
                return self.complete(prompt).text

        db_writes = []

        class _FakeSQLClient:
            def save_digest(self, *args, **kwargs):
                db_writes.append(("save_digest", args, kwargs))

            def save_nli_shadow(self, *args, **kwargs):
                db_writes.append(("save_nli_shadow", args, kwargs))

            def increment_api_call_count(self, *args, **kwargs):
                db_writes.append(("increment_api_call_count", args, kwargs))

        class _FakeGenerator:
            def __init__(self, ds, usage=None, **_kwargs):
                assert usage is None, "replay_newsletter_v2 must pass usage=None (zero api_usage_log writes)"
                self.ds = ds
                # Deliberately expose ONLY `_summarizer` (no `.summarizer`), matching real NewsletterGenerator
                self._summarizer = _MeterableStubSummarizer()

            def plan(self, target_date: date) -> ng.DayPlan:
                self._summarizer.complete("plan cluster summary prompt")
                c1 = _cluster(
                    "BI tahan suku bunga acuan 6,00%",
                    "Bank Indonesia mempertahankan BI Rate di level 6,00%.",
                    portals=12,
                    posted_at=20261215,
                    sid=501,
                    slug="bi-rate",
                )
                c2 = _cluster(
                    "Kemenkeu terbitkan SBN ritel Rp25 triliun",
                    "Kemenkeu menawarkan SBN ritel Rp25 triliun bagi investor domestik.",
                    portals=10,
                    posted_at=20261215,
                    sid=502,
                    slug="sbn-ritel",
                )
                c3 = _cluster(
                    "Adaro ekspansi smelter aluminium Rp12 triliun",
                    "Adaro menyiapkan Rp12 triliun untuk smelter aluminium baru.",
                    portals=9,
                    posted_at=20261215,
                    sid=503,
                    slug="adaro",
                )
                sections = [{"topic": "macro_policy", "clusters": [c1, c2, c3]}]
                articles = [a for s in sections for c in s["clusters"] for a in c.articles]
                return ng.DayPlan(date=target_date, articles=articles, vectors=[], sections=sections, stats=ng.SummaryStats())

        assert not hasattr(_FakeGenerator, "summarizer")
        monkeypatch.setattr(sa_mod, "SQLAlchemyClient", _FakeSQLClient)
        monkeypatch.setattr(pn_mod, "ReadOnlyNewsletterDataSource", lambda client: MagicMock(_client=client))
        monkeypatch.setattr(ng, "NewsletterGenerator", _FakeGenerator)

        rc = rnv2.main(["--dates", "2026-12-15", "--out-dir", str(tmp_path)])
        assert rc == 0
        assert db_writes == []

        out = capsys.readouterr().out
        summary = json.loads(out)
        assert len(summary["days"]) == 1
        day_res = summary["days"][0]
        assert day_res["input_tokens"] > 0
        assert day_res["output_tokens"] > 0
        assert day_res["cost_usd"] > 0
        assert summary["total_input_tokens"] == day_res["input_tokens"]
        assert summary["total_output_tokens"] == day_res["output_tokens"]
        assert summary["total_cost_usd"] == day_res["cost_usd"]

        expected_cost = round(
            peak_hours.cost_usd(
                day_res["input_tokens"],
                day_res["output_tokens"],
                peak=False,
                model="deepseek-v4-flash",
            ),
            6,
        )
        assert abs(day_res["cost_usd"] - expected_cost) <= 1e-6

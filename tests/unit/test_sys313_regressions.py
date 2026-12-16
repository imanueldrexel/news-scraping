"""SYS-313 (#670) Round 2 regression tests for QA blockers B1, B2, and nit N1."""
import ast
from datetime import date
from pathlib import Path

from newscrawler.core.market_strip import build_market_strip, classify_benchmark
from tests.unit.test_sys313_acceptance import _cluster


class TestB1WeeklyPercentAcrossFields:
    def test_b1_ihsg_sepekan_in_judul_not_leaked_via_inti(self):
        # Verbatim 2026-12-12 IHSG cluster (id=2 in 2026-12-12-sources.json)
        c = _cluster(
            judul="IHSG anjlok 4% sepekan, kapitalisasi pasar BEI susut Rp313 triliun",
            headline="IHSG Ambles 4% Sepekan, Simak Sentimen dan Rekomendasi Saham untuk Senin (14/12)",
            inti=(
                "IHSG melemah 4% ke level 5.194,490 pada Jumat (11/12/2026), "
                "kapitalisasi pasar BEI turun 3,44% jadi Rp8.779 triliun."
            ),
            sekilas="IHSG turun 4% ke 5.194,490 sepanjang 7-11 Desember 2026.",
            posted_at=20261212,
            portals=8,
            sid=1212,
            slug="ihsg-sepekan-1212",
        )
        strip = build_market_strip([{"topic": "markets", "clusters": [c]}], date(2026, 12, 12))
        ihsg = next((t for t in strip if t.symbol == "IHSG"), None)
        assert ihsg is not None
        assert "5.194,490" in ihsg.value
        assert "4%" not in ihsg.change
        assert "3,44%" not in ihsg.change
        assert ihsg.change == ""
        assert ihsg.change_pct is None


class TestB2ForbesWealthNotFabricatedAsIHSG:
    def test_b2_forbes_wealth_cluster_does_not_fabricate_ihsg(self):
        # Verbatim 2026-12-13 markets clusters (id=4 genuine IHSG vs id=6 Forbes 50 richest)
        c_ihsg = _cluster(
            judul="IHSG anjlok 39,93% sepanjang 2026 ke level 5.194,49",
            headline="Window Dressing Berpeluang Terjadi, Pasar Tunggu Putusan BI dan Reformasi BEI",
            inti=(
                "IHSG ditutup di level 5.194,49 pada Jumat (11/12/2026), "
                "anjlok 39,93% dari posisi awal tahun 8.646,94."
            ),
            sekilas="IHSG turun 3.452,45 poin atau 39,93% sejak awal 2026.",
            posted_at=20261213,
            portals=4,
            sid=12131,
            slug="ihsg-ytd-1213",
        )
        c_forbes = _cluster(
            judul="Kekayaan 50 orang terkaya Indonesia susut 42 persen pada 2026",
            headline="IHSG-Rupiah Lesu, Harta 50 Orang Terkaya RI Lenyap Rp 2.354 T",
            inti="Kekayaan gabungan 50 orang terkaya Indonesia turun 42 persen menjadi US$178 miliar pada 2026, menurut Forbes.",
            sekilas="Kekayaan 50 konglomerat Indonesia merosot 42 persen menjadi US$178 miliar.",
            source_text=(
                "Jakarta, Beritasatu.com – Kekayaan kolektif 50 orang terkaya Indonesia merosot 42% menjadi "
                "US$ 178 miliar (sekitar Rp 3.275,2 triliun) pada 2026, dari US$ 306 miliar "
                "(sekitar Rp 5.630,4 triliun) pada tahun sebelumnya."
            ),
            posted_at=20261213,
            portals=3,
            sid=12132,
            slug="forbes-1213",
        )
        assert classify_benchmark(c_forbes) is None
        strip = build_market_strip([{"topic": "markets", "clusters": [c_ihsg, c_forbes]}], date(2026, 12, 13))
        ihsg = next((t for t in strip if t.symbol == "IHSG"), None)
        assert ihsg is not None
        assert "5.630,4" not in ihsg.value
        assert "42" not in ihsg.change
        assert "39,93" not in ihsg.change
        assert "5.194,49" in ihsg.value
        assert ihsg.change == ""
        assert ihsg.change_pct is None

    def test_b2_ihsg_fallback_rejects_currency_and_scale_amounts(self):
        c_currency = _cluster(
            judul="IHSG lesu di tengah nilai transaksi Rp 5.630,4 triliun",
            inti="IHSG tertekan saat nilai kapitalisasi tercatat Rp 5.630,4 triliun pada 2026.",
            posted_at=20261213,
            portals=3,
            sid=12133,
            slug="ihsg-currency-only",
        )
        strip = build_market_strip([{"topic": "markets", "clusters": [c_currency]}], date(2026, 12, 13))
        assert all(t.symbol != "IHSG" for t in strip)


class TestN1SameClauseFlatDirectionAndNonzeroPercent:
    def test_n1_same_clause_flat_direction_never_emits_nonzero_percent(self):
        for verb in ("stabil", "stagnan", "mendatar"):
            c = _cluster(
                judul=f"Harga minyak Brent {verb} di US$ 84,78 per barel dengan rentang 0,4%",
                inti=f"Harga minyak Brent {verb} di US$ 84,78 per barel dengan fluktuasi 0,4% hari ini.",
                posted_at=20261215,
                portals=5,
                sid=12151,
                slug=f"brent-{verb}",
            )
            strip = build_market_strip([{"topic": "commodities_energy", "clusters": [c]}], date(2026, 12, 15))
            oil = next((t for t in strip if t.symbol == "MINYAK"), None)
            assert oil is not None
            assert "84,78" in oil.value
            assert oil.direction == "flat"
            assert oil.change == ""
            assert oil.change_pct is None


class TestR3UngroundedPrimaryValueRejected:
    def test_r3_ungrounded_primary_value_does_not_fallback_to_source_text(self):
        c = _cluster(
            judul="IHSG ditutup menguat 1,50% ke level 7.999,99",
            inti="IHSG naik 1,50% ke 7.999,99.",
            source_text="IHSG ditutup menguat 0,50% ke level 7.300,00 pada Rabu (16/12).",
            posted_at=20261216,
            portals=5,
            sid=12161,
            slug="ihsg-ungrounded-r3",
        )
        strip = build_market_strip([{"topic": "markets", "clusters": [c]}], date(2026, 12, 16))
        assert strip == []

    def test_r3_valueless_primary_still_falls_back_to_grounded_source_text(self):
        c = _cluster(
            judul="IHSG ditutup di zona hijau pada perdagangan hari ini",
            inti="Indeks Harga Saham Gabungan menguat pada penutupan perdagangan.",
            source_text="IHSG ditutup menguat 0,50% ke level 7.300,00 pada Rabu (16/12).",
            posted_at=20261216,
            portals=5,
            sid=12162,
            slug="ihsg-valueless-primary-r3",
        )
        strip = build_market_strip([{"topic": "markets", "clusters": [c]}], date(2026, 12, 16))
        assert len(strip) == 1
        assert strip[0].symbol == "IHSG"
        assert strip[0].value == "7.300,00"
        assert strip[0].change == "0,50%"
        assert strip[0].direction == "up"


class TestReplayNewsletterV2DotenvOrder:
    def test_load_dotenv_runs_before_newscrawler_core_imports(self):
        script_path = (
            Path(__file__).resolve().parents[2]
            / "scripts"
            / "experiments"
            / "replay_newsletter_v2.py"
        )
        tree = ast.parse(script_path.read_text(encoding="utf-8"))

        load_dotenv_line = None
        first_newscrawler_core_line = None

        for node in tree.body:
            if (
                load_dotenv_line is None
                and isinstance(node, ast.Expr)
                and isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Name)
                and node.value.func.id == "load_dotenv"
            ):
                load_dotenv_line = node.lineno
            elif first_newscrawler_core_line is None:
                if isinstance(node, ast.Import) and any(
                    alias.name.startswith("newscrawler.core") for alias in node.names
                ):
                    first_newscrawler_core_line = node.lineno
                elif (
                    isinstance(node, ast.ImportFrom)
                    and node.module
                    and node.module.startswith("newscrawler.core")
                ):
                    first_newscrawler_core_line = node.lineno

        assert load_dotenv_line is not None, (
            "replay_newsletter_v2.py must call load_dotenv() at module top level"
        )
        assert first_newscrawler_core_line is not None
        assert load_dotenv_line < first_newscrawler_core_line, (
            f"load_dotenv() (line {load_dotenv_line}) must run before newscrawler.core.* "
            f"imports (line {first_newscrawler_core_line})"
        )

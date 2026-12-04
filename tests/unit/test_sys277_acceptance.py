"""SYS-277 (#585): acceptance tests for the E1 ticker tagger and the `ticker` judge-panel task."""
import importlib.util
from pathlib import Path
import sys

import pytest

from newscrawler.core import judge_panel as jp
from newscrawler.core.extraction_provider import Completion


ROOT = Path(__file__).resolve().parents[2]
TAGGER_PATH = ROOT / "scripts" / "experiments" / "ticker_tagger_e1.py"
ANCHORS_PATH = ROOT / "newscrawler" / "core" / "ticker_anchors.py"


def _load_tagger():
    assert TAGGER_PATH.exists(), f"{TAGGER_PATH} is not built"
    spec = importlib.util.spec_from_file_location("ticker_tagger_e1", TAGGER_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _load_anchors():
    assert ANCHORS_PATH.exists(), f"{ANCHORS_PATH} is not built"
    from newscrawler.core import ticker_anchors

    return ticker_anchors


class _FakeJudge:
    def __init__(self, name, text):
        self.name, self.text, self.priced = name, text, True

    def complete(self, prompt):
        return Completion(self.text, 100, 10)


def test_ac1_code_with_finance_context_in_headline_is_tier_a():
    mod = _load_tagger()
    assert mod.tier(
        "Saham BBCA Menguat 2 Persen Usai Rilis Kinerja",
        "Jakarta - PT Bank Central Asia Tbk (BBCA) membukukan pertumbuhan kredit.",
        "BBCA",
    ) == "A"
    assert mod.tier(
        "Emiten BBRI Gelar RUPS Tahunan Pekan Ini",
        "Perseroan akan membahas pembagian dividen tahun buku.",
        "BBRI",
    ) == "A"
    assert mod.tier(
        "Telkom Indonesia Tbk (TLKM) Umumkan Ekspansi Data Center",
        "Langkah bisnis ini memperkuat infrastruktur digital.",
        "TLKM",
    ) == "A"
    assert mod.tier(
        "BBCA Gelar Pameran Seni di Jakarta",
        "Acara digelar akhir pekan dan dihadiri ratusan pengunjung.",
        "BBCA",
    ) is None


def test_ac1_target_harga_dipangkas_is_tier_f():
    mod = _load_tagger()
    assert mod.tier(
        "Prospek Laba DEWA Masih Menarik, tapi Target Harga Dipangkas",
        "Analis menilai saham PT Darma Henwa Tbk (DEWA) masih menarik dikoleksi.",
        "DEWA",
    ) == "F"
    assert mod.tier(
        "Target Harga Dipangkas, Analis Revisi Proyeksi Saham BBCA",
        "Riset sekuritas menyebut saham PT Bank Central Asia Tbk (BBCA) masih layak dipantau.",
        "BBCA",
    ) == "F"
    for head in (
        "Rekomendasi Saham BBRI Hari Ini",
        "Saham Pilihan Analis: BMRI untuk Perdagangan Selasa",
        "Saham TLKM Layak Dikoleksi di Tengah Pelemahan IHSG",
        "Prospek Saham ASII Usai Penjualan Otomotif Melambat",
    ):
        code = next(c for c in ("BBRI", "BMRI", "TLKM", "ASII") if c in head)
        assert mod.tier(head, f"Emiten {code} dibahas analis.", code) == "F", head


def test_ac1_top_gainer_list_is_tier_l():
    mod = _load_tagger()
    head = "10 Saham Top Gainer Perdagangan Senin, Ada OASA dan TOBA"
    body = (
        "Jakarta - Indeks Harga Saham Gabungan ditutup menguat.\n\n"
        "Saham PT Maharaksa Biru Energi Tbk (OASA) melonjak 24 persen. "
        "Saham PT TBS Energi Utama Tbk (TOBA) juga menguat 18 persen."
    )
    assert mod.tier(head, body, "OASA") == "L"
    assert mod.tier(head, body, "TOBA") == "L"

    # Opening >= 5 distinct tickers demotes even a headline-named ticker
    head_five = "Saham BBCA Menguat di Tengah Rombongan LQ45"
    body_five = (
        "Jakarta - Lima emiten menguat hari ini.\n\n"
        "PT Bank Central Asia Tbk (BBCA), PT Bank Rakyat Indonesia Tbk (BBRI), "
        "PT Bank Mandiri Tbk (BMRI), PT Telkom Indonesia Tbk (TLKM), dan PT Astra International Tbk (ASII) kompak naik."
    )
    assert mod.tier(head_five, body_five, "BBCA") == "L"

    # Ticker absent from headline with >= 3 distinct tickers in opening is L
    head_none = "Empat Emiten Bank Besar Kompak Catat Pertumbuhan Kredit"
    body_three = (
        "Jakarta - Kinerja perbankan membaik.\n\n"
        "PT Bank Central Asia Tbk (BBCA), PT Bank Rakyat Indonesia Tbk (BBRI), "
        "dan PT Bank Mandiri Tbk (BMRI) mencatat kenaikan laba."
    )
    assert mod.tier(head_none, body_three, "BBCA") == "L"


def test_ac1_suspensi_bei_badge_exempts_from_tier_l():
    mod = _load_tagger()
    head = "Ini 3 Emiten yang Disuspensi BEI: OASA, TOBA, dan DEWA"
    body = (
        "Jakarta - Bursa Efek Indonesia menghentikan sementara perdagangan sejumlah saham.\n\n"
        "Emiten yang terkena suspensi adalah PT Maharaksa Biru Energi Tbk (OASA), "
        "PT TBS Energi Utama Tbk (TOBA), PT Darma Henwa Tbk (DEWA), "
        "PT Bank Central Asia Tbk (BBCA), dan PT Bank Rakyat Indonesia Tbk (BBRI)."
    )
    assert mod.tier(head, body, "OASA") != "L"
    assert mod.tier(head, body, "OASA") == "A"

    head_lead = "Ini 3 Emiten yang Disuspensi BEI"
    body_lead = (
        "Jakarta - BEI menghentikan sementara tiga saham hari ini.\n\n"
        "Ketiganya adalah PT Maharaksa Biru Energi Tbk (OASA), "
        "PT TBS Energi Utama Tbk (TOBA), dan PT Darma Henwa Tbk (DEWA)."
    )
    assert mod.tier(head_lead, body_lead, "OASA") == "A"

    head_rights = "Tiga Emiten Gelar Rights Issue Bulan Ini: BBCA, BBRI, BMRI"
    body_rights = (
        "Jakarta - Aksi korporasi penambahan modal marak.\n\n"
        "PT Bank Central Asia Tbk (BBCA), PT Bank Rakyat Indonesia Tbk (BBRI), "
        "PT Bank Mandiri Tbk (BMRI), PT Telkom Indonesia Tbk (TLKM), dan PT Astra International Tbk (ASII) tercatat."
    )
    assert mod.tier(head_rights, body_rights, "BBCA") == "A"


def test_ac1_lowercase_bumi_koni_and_csis_never_tier_a():
    mod = _load_tagger()
    for head, body in (
        ("Saham sektor tambang bumi melesat di bursa", "Kode saham bumi tidak disebut, hanya komoditas bumi."),
        ("Emiten di bumi pertiwi bagi dividen", "Sejumlah emiten membagikan dividen kepada pemegang saham di bumi pertiwi."),
        ("Harga saham bumi naik 5%", "Pelaku pasar mencermati pergerakan saham sektor energi."),
    ):
        assert mod.tier(head, body, "BUMI") != "A"
        assert mod.tier(head, body, "bumi") is None

    assert mod.tier(
        "KONI Bahas Anggaran dan Prospek Saham Sponsor",
        "Komite Olahraga Nasional Indonesia (KONI) menyoroti dukungan bursa dan emiten.",
        "KONI",
    ) != "A"
    assert mod.tier(
        "CSIS Soroti Prospek Saham dan IHSG 2026",
        "Peneliti Centre for Strategic and International Studies (CSIS) menilai pasar saham tetap menarik.",
        "CSIS",
    ) != "A"
    assert mod.tier(
        "Saham KONI Jadi Perhatian Investor",
        "Pembahasan tentang KONI dan saham sektor olahraga.",
        "KONI",
    ) != "A"
    assert mod.tier(
        "Emiten CSIS Gelar Diskusi Ekonomi",
        "Diskusi CSIS mengenai kondisi ekonomi nasional.",
        "CSIS",
    ) != "A"


def test_ac2_ticker_panel_task_and_constructed_anchors_contract():
    assert "ticker" in jp.TASKS, "judge_panel has no 'ticker' task"
    task = jp.TASKS["ticker"]
    assert task.labels == ("about", "not_about")
    assert task.failing == "not_about"
    assert task.guide == "data/ticker_eval/ticker_guide.md"
    assert task.min_each >= 20

    guide_path = ROOT / task.guide
    assert guide_path.exists(), f"{guide_path} does not exist"

    # Strict-AND combination: any disagreement, unsure, or None becomes `not_about`
    for a, b in (
        ("about", "not_about"),
        ("not_about", "about"),
        ("about", "unsure"),
        ("unsure", "about"),
        ("about", None),
        (None, None),
    ):
        assert jp.combine(task, {"deepseek": a, "glm": b}).label == "not_about"
    assert jp.combine(task, {"deepseek": "about", "glm": "about"}).label == "about"

    panel_fail = jp.Panel(
        task,
        [_FakeJudge("deepseek", '{"label": "about", "why": "ok"}'), _FakeJudge("glm", "not json")],
        log_usage=lambda *a: None,
    )
    item = {
        "ticker": "BBCA",
        "company": "Bank Central Asia Tbk.",
        "date": "2026-10-15",
        "source": "KONTAN",
        "headline": "Laba BBCA Naik",
        "lead": "PT Bank Central Asia Tbk (BBCA) mencatat kenaikan laba.",
    }
    assert panel_fail.judge(item, key="k").label == "not_about"
    prompt = task.prompt("GUIDE", item)
    assert "GUIDE" in prompt and "BBCA" in prompt and "Bank Central Asia" in prompt

    ta = _load_anchors()
    about_cands = [
        ta.TickerCandidate(100 + i, f"2026-10-{(i % 20) + 1:02d}", "KONTAN", f"T{i:03d}", f"Perusahaan {i} Tbk.", f"Laba T{i:03d} Naik", f"PT Perusahaan {i} Tbk (T{i:03d}) naik.")
        for i in range(25)
    ]
    list_cands = [
        ta.TickerCandidate(200 + i, f"2026-10-{(i % 20) + 1:02d}", "IDXCHANNEL", f"L{i:03d}", f"Emiten List {i} Tbk.", "10 Saham Top Gainer", f"IHSG menguat, daftar emiten termasuk L{i:03d}.")
        for i in range(15)
    ]
    coll_cands = [
        ta.TickerCandidate(300 + i, f"2026-10-{(i % 20) + 1:02d}", "KOMPAS", "KONI" if i % 2 == 0 else "NATO", "Perdana Bangun Pusaka Tbk" if i % 2 == 0 else "Olympus Strategic Indonesia Tbk", "KONI Gelar Rapat" if i % 2 == 0 else "NATO Siaga", "Berita olahraga atau militer.")
        for i in range(15)
    ]
    built1 = ta.construct_ticker_anchors(about_cands, list_cands, coll_cands, seed=20261204)
    built2 = ta.construct_ticker_anchors(about_cands, list_cands, coll_cands, seed=20261204)
    assert [c.anchor for c in built1] == [c.anchor for c in built2]
    assert sum(c.anchor.label == "about" for c in built1) >= 20
    assert sum(c.anchor.label == "not_about" for c in built1) >= 20
    assert all(c.anchor.labeller == "constructed" for c in built1)
    assert {c.anchor.rule for c in built1} == {"code_anchored", "listed_only", "collision"}

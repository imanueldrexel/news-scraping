"""SYS-286 (#597): acceptance tests for E1 method search (frozen draws, arm A, arm B, winner rule)."""
import importlib.util
import json
from pathlib import Path
import sys

import pytest

from newscrawler.core.extraction_provider import Completion


ROOT = Path(__file__).resolve().parents[2]
ARMS_PATH = ROOT / "scripts" / "experiments" / "ticker_e1_arms.py"
SEARCH_PATH = ROOT / "scripts" / "experiments" / "ticker_e1_search.py"


def _load_module(name: str, path: Path):
    assert path.exists(), f"{path} is not built"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_ac1_frozen_draw_identical_with_newer_sitemaps_and_refuses_overwrite(tmp_path):
    arms = _load_module("ticker_e1_arms", ARMS_PATH)
    search = _load_module("ticker_e1_search", SEARCH_PATH)

    pool = [(sid, "BBCA" if sid % 2 == 0 else "BBRI") for sid in range(100, 151)]
    draw_path = tmp_path / "frozen_draw.json"

    written = arms.write_draw_file(draw_path, pool, n=10, seed=20261205)
    assert draw_path.exists()
    raw_before = draw_path.read_text(encoding="utf-8")
    payload = json.loads(raw_before)
    assert payload["max_sitemap_id"] == 150
    assert len(payload["keys"]) == 10
    assert [tuple(k) for k in payload["keys"]] == [tuple(k) for k in written["keys"]]

    # Pool grows with newer articles (sitemap_id > 150): draw keys must remain identical
    pool_plus_new = pool + [(sid, "TLKM") for sid in range(151, 201)]
    loaded_keys = arms.load_or_verify_draw(draw_path, pool_plus_new, seed=20261205)
    assert [tuple(k) for k in loaded_keys] == [tuple(k) for k in payload["keys"]]

    # Writing over an existing draw file without --out exits 2 and leaves the file intact
    with pytest.raises(SystemExit) as exc:
        arms.write_draw_file(draw_path, pool_plus_new, n=10, seed=20261205)
    assert exc.value.code == 2
    assert draw_path.read_text(encoding="utf-8") == raw_before

    with pytest.raises(SystemExit) as cli_exc:
        search.main(["--freeze-draw", str(draw_path)])
    assert cli_exc.value.code == 2
    assert draw_path.read_text(encoding="utf-8") == raw_before

    # Passing an explicit --out path writes the new file without touching the old one
    other_path = tmp_path / "frozen_draw_v2.json"
    arms.write_draw_file(draw_path, pool_plus_new, n=10, seed=20261205, out=other_path)
    assert other_path.exists()
    assert json.loads(other_path.read_text(encoding="utf-8"))["max_sitemap_id"] == 200
    assert draw_path.read_text(encoding="utf-8") == raw_before


def test_ac2_arm_a_two_sided_rules_and_sys277_cases():
    arms = _load_module("ticker_e1_arms", ARMS_PATH)

    # R1: single-word short alias in headline with finance context -> A
    assert arms.arm_a_tier(
        "Saham BRI Menguat",
        "Jakarta - Perseroan membukukan pertumbuhan kredit solid pada kuartal ini.",
        "BBRI",
    ) == "A"
    assert arms.arm_a_tier(
        "Saham BRI Menguat",
        "",
        "BBRI",
    ) == "A"

    # Brand collision list: "BRI Liga 1" is not A (even if finance context appears elsewhere)
    assert arms.arm_a_tier(
        "BRI Liga 1 Kembali Bergulir Akhir Pekan Ini",
        "Kompetisi sepak bola nasional memasuki pekan ke-12.",
        "BBRI",
    ) != "A"
    assert arms.arm_a_tier(
        "BRI Liga 1 Didukung Sponsor Saham",
        "Turnamen sepak bola digelar dengan dukungan sponsor perbankan dan emiten.",
        "BBRI",
    ) != "A"

    # R2: headline ticker demoted by open>=5 in a headline naming <= 2 tickers -> A
    body_five = (
        "Jakarta - Lima emiten perbankan dan telekomunikasi mencatat pergerakan.\n\n"
        "PT Bank Central Asia Tbk (BBCA), PT Bank Rakyat Indonesia Tbk (BBRI), "
        "PT Bank Mandiri Tbk (BMRI), PT Telkom Indonesia Tbk (TLKM), dan PT Astra International Tbk (ASII) masuk daftar."
    )
    assert arms.arm_a_tier(
        "Saham BBCA Cetak Laba Rekor Rp 50 Triliun",
        body_five,
        "BBCA",
    ) == "A"
    assert arms.arm_a_tier(
        "Saham BBCA dan BBRI Catat Kenaikan Kredit",
        body_five,
        "BBCA",
    ) == "A"

    # L1: market-flow headline is L
    assert arms.arm_a_tier(
        "Duit Asing Keluar Rp484 M, BBCA hingga BRMS Paling Banyak Dilepas",
        "Jakarta - Investor asing mencatatkan jual bersih pada perdagangan kemarin.",
        "BRMS",
    ) == "L"
    assert arms.arm_a_tier(
        "Asing Akumulasi Rp 1,72 Triliun, Saham BBCA, ASII, dan DSSA Paling Banyak Diserok",
        "Jakarta - Arus dana asing masuk ke bursa domestik.",
        "ASII",
    ) == "L"

    # SYS-277 AC1 cases keep their tiers
    assert arms.arm_a_tier(
        "Saham BBCA Menguat 2 Persen Usai Rilis Kinerja",
        "Jakarta - PT Bank Central Asia Tbk (BBCA) membukukan pertumbuhan kredit.",
        "BBCA",
    ) == "A"
    assert arms.arm_a_tier(
        "Emiten BBRI Gelar RUPS Tahunan Pekan Ini",
        "Perseroan akan membahas pembagian dividen tahun buku.",
        "BBRI",
    ) == "A"
    assert arms.arm_a_tier(
        "Telkom Indonesia Tbk (TLKM) Umumkan Ekspansi Data Center",
        "Langkah bisnis ini memperkuat infrastruktur digital.",
        "TLKM",
    ) == "A"
    assert arms.arm_a_tier(
        "BBCA Gelar Pameran Seni di Jakarta",
        "Acara digelar akhir pekan dan dihadiri ratusan pengunjung.",
        "BBCA",
    ) is None

    assert arms.arm_a_tier(
        "Prospek Laba DEWA Masih Menarik, tapi Target Harga Dipangkas",
        "Analis menilai saham PT Darma Henwa Tbk (DEWA) masih menarik dikoleksi.",
        "DEWA",
    ) == "F"
    assert arms.arm_a_tier(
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
        assert arms.arm_a_tier(head, f"Emiten {code} dibahas analis.", code) == "F", head

    head_top = "10 Saham Top Gainer Perdagangan Senin, Ada OASA dan TOBA"
    body_top = (
        "Jakarta - Indeks Harga Saham Gabungan ditutup menguat.\n\n"
        "Saham PT Maharaksa Biru Energi Tbk (OASA) melonjak 24 persen. "
        "Saham PT TBS Energi Utama Tbk (TOBA) juga menguat 18 persen."
    )
    assert arms.arm_a_tier(head_top, body_top, "OASA") == "L"
    assert arms.arm_a_tier(head_top, body_top, "TOBA") == "L"

    assert arms.arm_a_tier(
        "Saham BBCA Menguat di Tengah Rombongan LQ45",
        body_five,
        "BBCA",
    ) == "L"

    assert arms.arm_a_tier(
        "Empat Emiten Bank Besar Kompak Catat Pertumbuhan Kredit",
        (
            "Jakarta - Kinerja perbankan membaik.\n\n"
            "PT Bank Central Asia Tbk (BBCA), PT Bank Rakyat Indonesia Tbk (BBRI), "
            "dan PT Bank Mandiri Tbk (BMRI) mencatat kenaikan laba."
        ),
        "BBCA",
    ) == "L"

    assert arms.arm_a_tier(
        "Ini 3 Emiten yang Disuspensi BEI: OASA, TOBA, dan DEWA",
        (
            "Jakarta - Bursa Efek Indonesia menghentikan sementara perdagangan sejumlah saham.\n\n"
            "Emiten yang terkena suspensi adalah PT Maharaksa Biru Energi Tbk (OASA), "
            "PT TBS Energi Utama Tbk (TOBA), PT Darma Henwa Tbk (DEWA), "
            "PT Bank Central Asia Tbk (BBCA), dan PT Bank Rakyat Indonesia Tbk (BBRI)."
        ),
        "OASA",
    ) == "A"
    assert arms.arm_a_tier(
        "Ini 3 Emiten yang Disuspensi BEI",
        (
            "Jakarta - BEI menghentikan sementara tiga saham hari ini.\n\n"
            "Ketiganya adalah PT Maharaksa Biru Energi Tbk (OASA), "
            "PT TBS Energi Utama Tbk (TOBA), dan PT Darma Henwa Tbk (DEWA)."
        ),
        "OASA",
    ) == "A"
    assert arms.arm_a_tier(
        "Tiga Emiten Gelar Rights Issue Bulan Ini: BBCA, BBRI, BMRI",
        (
            "Jakarta - Aksi korporasi penambahan modal marak.\n\n"
            "PT Bank Central Asia Tbk (BBCA), PT Bank Rakyat Indonesia Tbk (BBRI), "
            "PT Bank Mandiri Tbk (BMRI), PT Telkom Indonesia Tbk (TLKM), dan PT Astra International Tbk (ASII) tercatat."
        ),
        "BBCA",
    ) == "A"

    for head, body in (
        ("Saham sektor tambang bumi melesat di bursa", "Kode saham bumi tidak disebut, hanya komoditas bumi."),
        ("Emiten di bumi pertiwi bagi dividen", "Sejumlah emiten membagikan dividen kepada pemegang saham di bumi pertiwi."),
        ("Harga saham bumi naik 5%", "Pelaku pasar mencermati pergerakan saham sektor energi."),
    ):
        assert arms.arm_a_tier(head, body, "BUMI") != "A"
        assert arms.arm_a_tier(head, body, "bumi") is None

    assert arms.arm_a_tier(
        "KONI Bahas Anggaran dan Prospek Saham Sponsor",
        "Komite Olahraga Nasional Indonesia (KONI) menyoroti dukungan bursa dan emiten.",
        "KONI",
    ) != "A"
    assert arms.arm_a_tier(
        "CSIS Soroti Prospek Saham dan IHSG 2026",
        "Peneliti Centre for Strategic and International Studies (CSIS) menilai pasar saham tetap menarik.",
        "CSIS",
    ) != "A"


def test_ac3_arm_b_verifier_routing_fail_closed_usage_and_family_guard():
    arms = _load_module("ticker_e1_arms", ARMS_PATH)
    search = _load_module("ticker_e1_search", SEARCH_PATH)

    calls = []
    usage_rows = []
    spent = [0.0]
    reply_box = {"mode": "ok", "label": "about"}

    def fake_complete(prompt: str) -> Completion:
        calls.append(prompt)
        if reply_box["mode"] == "error":
            raise RuntimeError("502 bad gateway")
        if reply_box["mode"] == "timeout":
            raise TimeoutError("request timed out")
        return Completion(json.dumps({"label": reply_box["label"], "why": "test"}), 200, 12)

    def fake_log(api_name: str, in_tok: int, out_tok: int, usd: float) -> None:
        usage_rows.append((api_name, in_tok, out_tok, usd))

    verifier = arms.ArmBVerifier(
        model="qwen3.8-flash",
        guide_text="GUIDE",
        complete_fn=fake_complete,
        log_usage=fake_log,
        get_daily_spend=lambda api_name: spent[0],
        daily_cap_usd=1.00,
    )

    # 1. Rules-clear A -> 0 calls, alert
    dec_clear_a = verifier.decide(
        "Saham BBCA Menguat 2 Persen Usai Rilis Kinerja",
        "Jakarta - PT Bank Central Asia Tbk (BBCA) membukukan pertumbuhan kredit.",
        "BBCA",
        company="Bank Central Asia Tbk.",
    )
    assert dec_clear_a.route == "alert"
    assert dec_clear_a.tier == "A"
    assert len(calls) == 0

    # 2. Rules-clear L / F -> 0 calls, digest
    dec_clear_l = verifier.decide(
        "10 Saham Top Gainer Perdagangan Senin, Ada OASA dan TOBA",
        "Jakarta - PT Maharaksa Biru Energi Tbk (OASA) melonjak.",
        "OASA",
    )
    assert dec_clear_l.route == "digest"
    assert len(calls) == 0

    dec_clear_f = verifier.decide(
        "Rekomendasi Saham BBRI Hari Ini",
        "Emiten BBRI dibahas analis.",
        "BBRI",
    )
    assert dec_clear_f.route == "digest"
    assert len(calls) == 0

    # 3. Ambiguous-band case -> exactly 1 call; about -> alert, not_about -> digest
    amb_head = "BCA Dukung Djampi Jawi, Transaksi Bisnis Jamu Naik 15%"
    amb_body = "Jakarta - PT Bank Central Asia Tbk (BBCA) mendukung UMKM jamu di Yogyakarta."
    reply_box["mode"], reply_box["label"] = "ok", "about"
    dec_amb_yes = verifier.decide(amb_head, amb_body, "BBCA", company="Bank Central Asia Tbk.")
    assert len(calls) == 1
    assert dec_amb_yes.route == "alert"
    assert dec_amb_yes.tier == "A"
    assert usage_rows[-1][0] == "ticker-verify:qwen3.8-flash"

    reply_box["mode"], reply_box["label"] = "ok", "not_about"
    dec_amb_no = verifier.decide(
        "KPK Telusuri Cukai Djarum Sejak 2010: Dampaknya ke Saham BBCA?",
        "Jakarta - Pengamat menyoroti saham PT Bank Central Asia Tbk (BBCA).",
        "BBCA",
        company="Bank Central Asia Tbk.",
    )
    assert len(calls) == 2
    assert dec_amb_no.route == "digest"
    assert dec_amb_no.tier != "A"
    assert usage_rows[-1][0] == "ticker-verify:qwen3.8-flash"

    # 4. Fail-closed on error, timeout, or spent daily cap -> digest, never alert
    reply_box["mode"] = "error"
    dec_err = verifier.decide(amb_head, amb_body, "BBCA")
    assert dec_err.route == "digest"
    assert dec_err.tier != "A"

    reply_box["mode"] = "timeout"
    dec_to = verifier.decide(amb_head, amb_body, "BBCA")
    assert dec_to.route == "digest"
    assert dec_to.tier != "A"

    calls_before_cap = len(calls)
    spent[0] = 1.00
    reply_box["mode"], reply_box["label"] = "ok", "about"
    dec_cap = verifier.decide(amb_head, amb_body, "BBCA")
    assert len(calls) == calls_before_cap
    assert dec_cap.route == "digest"
    assert dec_cap.tier != "A"

    # 5. Out-of-family guard: deepseek or glm refuses to start (exit 2)
    for bad_model in ("deepseek-v4-flash", "deepseek-flash", "glm-5.3-flash", "GLM-5.2"):
        with pytest.raises(SystemExit) as m_exc:
            arms.ArmBVerifier(
                model=bad_model,
                guide_text="GUIDE",
                complete_fn=fake_complete,
                log_usage=fake_log,
            )
        assert m_exc.value.code == 2

        with pytest.raises(SystemExit) as v_exc:
            search.validate_verifier_model(bad_model)
        assert v_exc.value.code == 2

        with pytest.raises(SystemExit) as cli_exc:
            search.main(["--dev", "--verifier-model", bad_model])
        assert cli_exc.value.code == 2


def test_ac4_winner_rule_helper():
    arms = _load_module("ticker_e1_arms", ARMS_PATH)
    assert arms.pick_winner(0.965, 0.78, 0.990, 0.90) == "A"
    assert arms.pick_winner(0.964, 0.85, 0.965, 0.78) == "B"
    assert arms.pick_winner(0.970, 0.779, 0.970, 0.78) == "B"
    assert arms.pick_winner(0.950, 0.80, 0.960, 0.82) == "NONE"

"""SYS-287 (#598): acceptance tests for Arm B' list-headline demotion, disjoint frozen draw, and T2 freeze."""
import hashlib
import importlib.util
import inspect
import json
from pathlib import Path
import sys

import pytest

from newscrawler.core import judge_panel as jp
from newscrawler.core.extraction_provider import Completion


ROOT = Path(__file__).resolve().parents[2]
ARMS_PATH = ROOT / "scripts" / "experiments" / "ticker_e1_arms.py"
SEARCH_PATH = ROOT / "scripts" / "experiments" / "ticker_e1_search.py"
E1_PATH = ROOT / "scripts" / "experiments" / "ticker_e1.py"
GUIDE_PATH = ROOT / "data" / "ticker_eval" / "ticker_guide.md"
ARM_B_DRAW_PATH = ROOT / "data" / "ticker_eval" / "e1_dev_20261205_arm_b.json"


def _load_module(name: str, path: Path):
    assert path.exists(), f"{path} is not built"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_ac1_arm_b_prime_list_headline_demotion():
    arms = _load_module("ticker_e1_arms", ARMS_PATH)
    tt = _load_module("ticker_tagger_e1", ROOT / "scripts" / "experiments" / "ticker_tagger_e1.py")

    assert "b_prime" in inspect.signature(arms.arm_b_route).parameters

    u = tt.load_default_universe()
    sm, sr = arms._default_shorts()

    # 1. Both SYS-286 failure headlines route to clear_L in B' mode (and stay ambiguous in B mode).
    h_450629 = "Jangan Terlewat! 4 Emiten Cum Date Dividen Hari Ini"
    b_450629 = (
        "Jakarta - Keempat emiten tersebut adalah PT Nusantara Pelabuhan Handal Tbk (PORT), "
        "PT Total Bangun Persada Tbk (TOTL), PT Ultrajaya Milk Industry Tbk (ULTJ), "
        "dan PT Bank Central Asia Tbk (BBCA)."
    )
    for t in ("PORT", "TOTL"):
        assert arms.arm_b_route(h_450629, b_450629, t, u, sm, sr) == "ambiguous"
        assert arms.arm_b_route(h_450629, b_450629, t, u, sm, sr, b_prime=True) == "clear_L"

    h_495010 = "Membidik Potensi Cuan Kamis, 26 November 2026: Saham KDTN, ASII, BMRI"
    b_495010 = "Jakarta - BRI Danareksa Sekuritas memberikan rekomendasi tiga saham, KDTN, ASII, dan BMRI."
    for t in ("KDTN", "ASII", "BMRI"):
        assert arms.arm_b_route(h_495010, b_495010, t, u, sm, sr) == "ambiguous"
        assert arms.arm_b_route(h_495010, b_495010, t, u, sm, sr, b_prime=True) == "clear_L"

    # 2. >= 3 tickers via codes + multi-word aliases + short aliases (with and without body finance ctx)
    h_kurs = "Periksa Kurs Dolar AS-Rupiah di Bank Mandiri, BNI, BCA, dan BRI Hari Jumat (20/11)"
    for t in ("BMRI", "BBNI", "BBCA", "BBRI"):
        assert arms.arm_b_route(h_kurs, "", t, u, sm, sr, b_prime=True) == "clear_L"

    h_mixed = "Saham Bank Central Asia, BRI, dan TLKM Catat Kenaikan"
    b_mixed = "Jakarta - Ketiga emiten perbankan dan telekomunikasi mencatat pertumbuhan."
    for t in ("BBCA", "BBRI", "TLKM"):
        assert arms.arm_b_route(h_mixed, b_mixed, t, u, sm, sr, b_prime=True) == "clear_L"

    # 3. <digit N >= 2> Emiten|Saham variants and negative controls
    assert (
        arms.arm_b_route(
            "2 Saham Energi Catat Lonjakan Volume",
            "Jakarta - PT Alamtri Resources Indonesia Tbk (ADRO) menguat di bursa.",
            "ADRO",
            u,
            sm,
            sr,
            b_prime=True,
        )
        == "clear_L"
    )
    assert (
        arms.arm_b_route(
            "10 Emiten Bagi Dividen Pekan Ini",
            "Jakarta - PT Bank Central Asia Tbk (BBCA) masuk daftar pembagian dividen.",
            "BBCA",
            u,
            sm,
            sr,
            b_prime=True,
        )
        == "clear_L"
    )
    assert (
        arms.arm_b_route(
            "1 Emiten Cetak Laba Rekor: Saham BBCA",
            "Jakarta - PT Bank Central Asia Tbk (BBCA) mencatat laba bersih.",
            "BBCA",
            u,
            sm,
            sr,
            b_prime=True,
        )
        == "clear_A"
    )
    assert (
        arms.arm_b_route(
            "Bos Blue Bird (BIRD) Borong 675.800 Saham BIRD, Senilai Rp997,43 Juta",
            "Jakarta - PT Blue Bird Tbk (BIRD) melaporkan transaksi pembelian saham.",
            "BIRD",
            u,
            sm,
            sr,
            b_prime=True,
        )
        != "clear_L"
    )

    # 4. Exempt headlines keep their non-clear_L routing in B' mode
    assert (
        arms.arm_b_route(
            "Ini 3 Emiten yang Disuspensi BEI: OASA, TOBA, dan DEWA",
            "Jakarta - BEI menghentikan sementara perdagangan saham OASA, TOBA, dan DEWA.",
            "OASA",
            u,
            sm,
            sr,
            b_prime=True,
        )
        != "clear_L"
    )
    assert (
        arms.arm_b_route(
            "3 Emiten Gelar Rights Issue: BBCA, BBRI, BMRI",
            "Jakarta - PT Bank Central Asia Tbk (BBCA) menggelar penambahan modal.",
            "BBCA",
            u,
            sm,
            sr,
            b_prime=True,
        )
        != "clear_L"
    )

    # 5. Headline naming 2 tickers and single-ticker clear_A keep their SYS-286 bands
    h_two = "Saham BBCA dan BBRI Catat Kenaikan Kredit"
    b_two = (
        "Jakarta - PT Bank Central Asia Tbk (BBCA) dan PT Bank Rakyat Indonesia Tbk (BBRI) "
        "membukukan pertumbuhan kredit."
    )
    assert arms.arm_b_route(h_two, b_two, "BBCA", u, sm, sr, b_prime=True) == arms.arm_b_route(
        h_two, b_two, "BBCA", u, sm, sr, b_prime=False
    )

    h_clear_a = "Saham BBCA Menguat 2 Persen Usai Rilis Kinerja"
    b_clear_a = "Jakarta - PT Bank Central Asia Tbk (BBCA) membukukan pertumbuhan kredit."
    assert arms.arm_b_route(h_clear_a, b_clear_a, "BBCA", u, sm, sr, b_prime=False) == "clear_A"
    assert arms.arm_b_route(h_clear_a, b_clear_a, "BBCA", u, sm, sr, b_prime=True) == "clear_A"

    # 6. ArmBVerifier in B' mode makes 0 verifier calls on both failure headlines
    calls = []
    verifier = arms.ArmBVerifier(
        model="qwen3.8-flash",
        guide_text="GUIDE",
        complete_fn=lambda p: (calls.append(p), Completion(json.dumps({"label": "about", "why": "x"}), 10, 5))[1],
        log_usage=lambda *args: None,
        universe=u,
        short_map=sm,
        b_prime=True,
    )
    d1 = verifier.decide(h_450629, b_450629, "PORT")
    d2 = verifier.decide(h_495010, b_495010, "ASII")
    assert d1.route == "digest" and d1.tier == "L" and d1.band == "clear_L"
    assert d2.route == "digest" and d2.tier == "L" and d2.band == "clear_L"
    assert len(calls) == 0


def test_ac2_b_prime_disjoint_frozen_draw_and_overwrite_guard(tmp_path):
    arms = _load_module("ticker_e1_arms", ARMS_PATH)
    search = _load_module("ticker_e1_search", SEARCH_PATH)

    assert "exclude" in inspect.signature(arms.write_draw_file).parameters
    assert ARM_B_DRAW_PATH.exists(), f"missing frozen arm-B draw at {ARM_B_DRAW_PATH}"

    arm_b_payload = json.loads(ARM_B_DRAW_PATH.read_text(encoding="utf-8"))
    arm_b_keys = [(int(sid), str(t)) for sid, t in arm_b_payload["keys"]]
    max_sid = int(arm_b_payload["max_sitemap_id"])
    assert max_sid == 530222
    assert len(arm_b_keys) == 150

    # Build pool <= max_sid containing all arm-B keys + 250 fresh keys + 40 keys above max_sid
    arm_b_set = set(arm_b_keys)
    fresh_keys = [(100000 + i, "BBCA") for i in range(250) if (100000 + i, "BBCA") not in arm_b_set]
    newer_keys = [(max_sid + 1 + i, "TLKM") for i in range(40)]
    pool = arm_b_keys + fresh_keys + newer_keys

    b_prime_path = tmp_path / "e1_dev_20261205_arm_b_prime.json"
    written = arms.write_draw_file(
        b_prime_path,
        pool,
        n=150,
        seed=20261205,
        max_sitemap_id=max_sid,
        exclude=arm_b_keys,
    )
    assert b_prime_path.exists()
    raw_before = b_prime_path.read_text(encoding="utf-8")
    payload = json.loads(raw_before)
    keys = [(int(sid), str(t)) for sid, t in payload["keys"]]

    assert int(payload["max_sitemap_id"]) == max_sid
    assert len(keys) == 150
    assert keys == [(int(sid), str(t)) for sid, t in written["keys"]]
    assert set(keys).isdisjoint(arm_b_set)
    assert all(sid <= max_sid for sid, _ in keys)

    # Re-draw over the same pool (and with additional articles above max_sid) gives identical keys
    assert arms.load_or_verify_draw(b_prime_path, pool, seed=20261205, exclude=arm_b_keys) == keys
    assert (
        arms.load_or_verify_draw(
            b_prime_path,
            pool + [(600000 + i, "ASII") for i in range(20)],
            seed=20261205,
            exclude=arm_b_keys,
        )
        == keys
    )

    # Overwriting existing B' draw file exits 2 unless --out is given
    with pytest.raises(SystemExit) as exc:
        arms.write_draw_file(
            b_prime_path,
            pool,
            n=150,
            seed=20261205,
            max_sitemap_id=max_sid,
            exclude=arm_b_keys,
        )
    assert exc.value.code == 2
    assert b_prime_path.read_text(encoding="utf-8") == raw_before

    with pytest.raises(SystemExit) as cli_exc:
        search.main(["--freeze-b-prime-draw", str(b_prime_path)])
    assert cli_exc.value.code == 2
    assert b_prime_path.read_text(encoding="utf-8") == raw_before

    # Explicit --out writes to the new target without touching the existing draw file
    alt_path = tmp_path / "e1_dev_20261205_arm_b_prime_v2.json"
    arms.write_draw_file(
        b_prime_path,
        pool,
        n=150,
        seed=20261205,
        out=alt_path,
        max_sitemap_id=max_sid,
        exclude=arm_b_keys,
    )
    assert alt_path.exists()
    assert b_prime_path.read_text(encoding="utf-8") == raw_before


def test_ac3_t2_freeze_selection_payload_and_overwrite_guard(tmp_path):
    arms = _load_module("ticker_e1_arms", ARMS_PATH)
    search = _load_module("ticker_e1_search", SEARCH_PATH)
    e1 = _load_module("ticker_e1", E1_PATH)

    assert hasattr(arms, "pick_t2_arm") and hasattr(arms, "write_t2_freeze_file")

    # Selection rule: pick B' iff LB(B') > LB(B) strictly AND recall(B') >= 0.78; else B
    assert arms.pick_t2_arm(0.9510, 0.8355, 0.9650, 0.78) == "B'"
    assert arms.pick_t2_arm(0.9510, 0.8355, 0.9511, 0.82) == "B'"
    assert arms.pick_t2_arm(0.9510, 0.8355, 0.9510, 0.85) == "B"
    assert arms.pick_t2_arm(0.9510, 0.8355, 0.9400, 0.90) == "B"
    assert arms.pick_t2_arm(0.9510, 0.8355, 0.9750, 0.779) == "B"

    guide = GUIDE_PATH.read_text(encoding="utf-8")
    template_item = {
        "ticker": "{ticker}",
        "company": "{company}",
        "date": "{date}",
        "source": "{source}",
        "headline": "{headline}",
        "lead": "{lead}",
    }
    expected_prompt_sha = hashlib.sha256(jp.TICKER.prompt(guide, template_item).encode("utf-8")).hexdigest()

    freeze_path = tmp_path / "e1_t2_frozen.json"
    written = arms.write_t2_freeze_file(
        freeze_path,
        arm="B'",
        verifier_model="qwen3.8-flash",
        guide_text=guide,
        dev_results={"seed": 20261205},
    )
    assert freeze_path.exists()
    raw_before = freeze_path.read_text(encoding="utf-8")
    payload = json.loads(raw_before)
    assert payload == written
    assert payload["arm"] == "B'"
    assert payload["verifier_model"] == "qwen3.8-flash"
    assert payload["verifier_prompt_sha256"] == expected_prompt_sha
    assert payload["guide_sha256"] == e1.FROZEN_GUIDE_SHA256
    assert payload["rules"]["b_prime"] is True
    assert payload["rules"]["list_headline_demotion"] is True
    assert payload["rules"]["list_headline_min_tickers"] == 3
    assert isinstance(payload["rules"]["list_count_regex"], str) and payload["rules"]["list_count_regex"]

    # Overwriting an existing freeze file exits 2 and preserves bytes
    with pytest.raises(SystemExit) as exc:
        arms.write_t2_freeze_file(
            freeze_path,
            arm="B",
            verifier_model="qwen3.8-flash",
            guide_text=guide,
        )
    assert exc.value.code == 2
    assert freeze_path.read_text(encoding="utf-8") == raw_before

    with pytest.raises(SystemExit) as cli_exc:
        search.main(["--freeze-t2", str(freeze_path)])
    assert cli_exc.value.code == 2
    assert freeze_path.read_text(encoding="utf-8") == raw_before

    # Freeze payload for arm="B" turns off B' list-headline demotion
    freeze_b_path = tmp_path / "e1_t2_frozen_b.json"
    payload_b = arms.write_t2_freeze_file(
        freeze_b_path,
        arm="B",
        verifier_model="qwen3.8-flash",
        guide_text=guide,
    )
    assert payload_b["arm"] == "B"
    assert payload_b["verifier_prompt_sha256"] == expected_prompt_sha
    assert payload_b["rules"]["b_prime"] is False
    assert payload_b["rules"]["list_headline_demotion"] is False

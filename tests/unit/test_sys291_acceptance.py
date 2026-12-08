"""SYS-291 (#603): acceptance tests for the production ticker tagger (frozen Arm B'), badges, verifier, held-out draw."""
import hashlib
import importlib
import importlib.util
import inspect
import json
from pathlib import Path
import sys

import pytest

from newscrawler.core.extraction_provider import Completion


ROOT = Path(__file__).resolve().parents[2]
FROZEN_PATH = ROOT / "data" / "ticker_eval" / "e1_t2_frozen.json"
GUIDE_PATH = ROOT / "data" / "ticker_eval" / "ticker_guide.md"
COLLISIONS_PATH = ROOT / "newscrawler" / "core" / "reference" / "ticker_collisions.txt"
BUILDER_PATH = ROOT / "scripts" / "build_ticker_collisions.py"
HELDOUT_SCRIPT = ROOT / "scripts" / "experiments" / "ticker_t2_heldout.py"
EXP_DIR = ROOT / "scripts" / "experiments"


def _load_module(name: str, path: Path):
    assert path.exists(), f"{path} is not built"
    for p in (str(EXP_DIR), str(ROOT)):
        if p not in sys.path:
            sys.path.insert(0, p)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _tagger():
    return importlib.import_module("newscrawler.core.ticker_tagger")


def _universe():
    return importlib.import_module("newscrawler.core.ticker_reference").load_reference_universe()


# (headline, body, ticker, frozen Arm B' band); None = the ticker is not tagged at all.
AC1_CASES = [
    # M5 collisions: NATO the alliance, KONI the sports committee (even beside a finance word)
    ("NATO Gelar Latihan Militer Terbesar di Eropa Timur",
     "Brussels - Pakta Pertahanan Atlantik Utara (NATO) menggelar latihan militer.", "NATO", None),
    ("KONI Targetkan 50 Medali Emas di SEA Games",
     "Jakarta - Komite Olahraga Nasional Indonesia (KONI) menargetkan medali.", "KONI", None),
    ("KONI Bahas Anggaran Atlet, Emiten Sponsor Ikut Hadir",
     "Jakarta - Komite Olahraga Nasional Indonesia (KONI) membahas anggaran bersama sponsor emiten.", "KONI", None),
    # M4: JSMR in a toll-traffic story, anchored only deep in the body
    ("Arus Lalu Lintas Tol Jagorawi Naik 20 Persen Jelang Libur Natal",
     "Jakarta - Volume kendaraan di tol Jagorawi meningkat jelang libur.\n\nPengendara diminta berhati-hati.\n\n"
     "Petugas menyiagakan derek di sejumlah titik.\n\n"
     "Pengelola tol, PT Jasa Marga (Persero) Tbk (JSMR), menyiapkan petugas tambahan. Saham perseroan stagnan.",
     "JSMR", "M"),
    # M4: BUMI in a market recap
    ("IHSG Ditutup Menguat, Saham BUMI dan BRMS Jadi Penggerak",
     "Jakarta - Indeks Harga Saham Gabungan (IHSG) ditutup menguat. Saham PT Bumi Resources Tbk (BUMI) naik.",
     "BUMI", "clear_L"),
    # SYS-287: N Emiten list headline and >= 3-ticker headline
    ("Jangan Terlewat! 4 Emiten Cum Date Dividen Hari Ini",
     "Jakarta - Keempat emiten tersebut adalah PT Nusantara Pelabuhan Handal Tbk (PORT), "
     "PT Total Bangun Persada Tbk (TOTL), PT Ultrajaya Milk Industry Tbk (ULTJ), dan PT Bank Central Asia Tbk (BBCA).",
     "PORT", "clear_L"),
    ("Membidik Potensi Cuan Kamis, 26 November 2026: Saham KDTN, ASII, BMRI",
     "Jakarta - BRI Danareksa Sekuritas memberikan rekomendasi tiga saham, KDTN, ASII, dan BMRI.", "ASII", "clear_L"),
    # Brand collision: BRI Liga 1 is a football league, not BBRI
    ("BRI Liga 1 Kembali Bergulir Akhir Pekan Ini",
     "Jakarta - Kompetisi sepak bola BRI Liga 1 kembali digelar.", "BBRI", None),
    ("BRI Liga 1 Didukung Sponsor Saham",
     "Jakarta - Emiten perbankan mendukung kompetisi sepak bola di bursa.", "BBRI", None),
    # Tier F wins over a SUSPENSI badge headline
    ("Rekomendasi Saham BREN Usai Suspensi Dicabut",
     "Jakarta - PT Barito Renewables Energy Tbk (BREN) kembali diperdagangkan.", "BREN", "F"),
    # Tier-L exemptions: a SUSPENSI/UMA or RIGHTS ISSUE/PP list headline is not clear_L
    ("Ini 3 Emiten yang Disuspensi BEI: OASA, TOBA, dan DEWA",
     "Jakarta - BEI menghentikan sementara perdagangan saham OASA, TOBA, dan DEWA.", "OASA", "ambiguous"),
    ("3 Emiten Gelar Rights Issue: BBCA, BBRI, BMRI",
     "Jakarta - PT Bank Central Asia Tbk (BBCA) menggelar penambahan modal.", "BBCA", "ambiguous"),
    # Single-ticker anchored headlines
    ("Saham BBCA Menguat 2 Persen Usai Rilis Kinerja",
     "Jakarta - PT Bank Central Asia Tbk (BBCA) membukukan pertumbuhan kredit.", "BBCA", "clear_A"),
    ("Saham BREN Disuspensi BEI Usai Lonjakan Harga",
     "Jakarta - Bursa Efek Indonesia menghentikan sementara perdagangan saham PT Barito Renewables Energy Tbk (BREN).",
     "BREN", "clear_A"),
    ("BCA Dukung Djampi Jawi, Transaksi Bisnis Jamu Naik 15%",
     "Jakarta - PT Bank Central Asia Tbk (BBCA) mendukung UMKM jamu di Yogyakarta.", "BBCA", "ambiguous"),
]

EXPERIMENT_TO_PRODUCTION_BAND = {
    "clear_A": "clear_A", "clear_L": "clear_L", "ambiguous": "ambiguous",
    "clear_F": "F", "clear_M": "M", "clear_none": None,
}


def test_ac1_tagger_routes_m4_m5_and_sys287_cases_to_frozen_arm_b_prime_bands():
    tg = _tagger()
    frozen = json.loads(FROZEN_PATH.read_text(encoding="utf-8"))

    # Pure: no I/O in the tagger module itself.
    src = Path(tg.__file__).read_text(encoding="utf-8")
    for banned in ("open(", "read_text", "psycopg2", "sqlalchemy", "requests", "openai"):
        assert banned not in src, f"ticker_tagger must be pure (found {banned!r})"

    # The production rule set is the frozen Arm B' rule set, byte for byte.
    assert frozen["arm"] == "B'"
    assert tg.RULE_SET == frozen["rules"]

    # The collision list is corpus-built by the builder script and equals the list Arm B' was measured with.
    assert BUILDER_PATH.exists()
    text = COLLISIONS_PATH.read_text(encoding="utf-8")
    assert "scripts/build_ticker_collisions.py" in text
    codes = {ln.strip() for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")}
    tt = _load_module("ticker_tagger_e1", EXP_DIR / "ticker_tagger_e1.py")
    assert codes == set(tt.DEFAULT_COLLISIONS)
    u = _universe()
    assert u.collisions == frozenset(codes)

    for head, body, ticker, band in AC1_CASES:
        assert tg.route(head, body, ticker, u) == band, (ticker, head)
        tags = tg.tag_article(head, body, u)
        assert tags.get(ticker) == band, (ticker, head, tags)
        assert None not in tags.values()
        assert set(tags.values()) <= {"clear_A", "clear_L", "ambiguous", "F", "M"}

    # Parity with the frozen experiment router on every case.
    arms = _load_module("ticker_e1_arms", EXP_DIR / "ticker_e1_arms.py")
    eu = tt.load_default_universe()
    sm, sr = arms._default_shorts()
    for head, body, ticker, _ in AC1_CASES:
        exp = arms.arm_b_route(head, body, ticker, eu, sm, sr, b_prime=True)
        assert tg.route(head, body, ticker, u) == EXPERIMENT_TO_PRODUCTION_BAND[exp], (ticker, head)

    # Builder's corpus count: codes in >= min_count non-finance articles without finance context, not the source.
    builder = _load_module("build_ticker_collisions", BUILDER_PATH)
    rows = (
        [("DETIK", "NATO Kirim Pasukan", "Aliansi NATO bersidang.")] * 10
        + [("KOMPAS", "KONI Gelar Rapat", "Atlet berlatih.")] * 9
        + [("CNBC", "Saham BBCA Naik", "Emiten BBCA di bursa.")] * 12
        + [("BALI", "BALI Diserbu Turis", "Wisatawan ramai.")] * 15
    )
    assert builder.count_collisions(rows, {"NATO", "KONI", "BBCA", "BALI"}, min_count=10) == frozenset({"NATO"})


def test_ac2_badges_emit_only_suspensi_uma_and_paywall():
    tb = importlib.import_module("newscrawler.core.ticker_badges")
    allowed = {"[SUSPENSI/UMA]", "[Paywall]"}
    plain = "https://www.kontan.co.id/news/saham-bren"

    assert tb.badges("Saham BREN Disuspensi BEI Usai Lonjakan Harga", plain, {"BREN": "A"}) == ["[SUSPENSI/UMA]"]
    assert tb.badges("BEI Cabut Suspensi Saham BREN, Perdagangan Kembali Dibuka", plain, {"BREN": "A"}) == ["[SUSPENSI/UMA]"]
    assert tb.badges("BEI Umumkan UMA atas Saham PTRO", plain, {"PTRO": "A"}) == ["[SUSPENSI/UMA]"]

    # Needs a tier-A ticker and finance context; Tier F wins over the badge.
    assert tb.badges("Saham BREN Disuspensi BEI Usai Lonjakan Harga", plain, {"BREN": "M"}) == []
    assert tb.badges("Saham BREN Disuspensi BEI Usai Lonjakan Harga", plain, {}) == []
    assert tb.badges("Akun Instagram Artis Disuspend Usai Unggahan Viral", plain, {"ARTI": "A"}) == []
    assert tb.badges("Rekomendasi Saham BREN Usai Suspensi Dicabut", plain, {"BREN": "A"}) == []
    assert tb.badges("Rekomendasi Saham BREN Usai Suspensi Dicabut", plain, {"BREN": "F"}) == []

    # [Paywall] for Kontan Insight URLs only.
    insight = "https://insight.kontan.co.id/news/bank-digital-berebut-nasabah"
    assert tb.badges("Bank Digital Berebut Nasabah", insight, {}) == ["[Paywall]"]
    assert tb.badges("Saham BREN Disuspensi BEI Usai Lonjakan Harga", insight, {"BREN": "A"}) == [
        "[SUSPENSI/UMA]", "[Paywall]",
    ]
    assert tb.badges("Bank Digital Berebut Nasabah", plain, {}) == []

    # Never DIVIDEN, LABA/LK, RIGHTS ISSUE/PP, M&A or INSIDER, even on a tier-A headline that names the event.
    for head, t in (
        ("BBCA Bagikan Dividen Rp 300 per Saham", "BBCA"),
        ("Laba Bersih BBRI Naik 10 Persen pada Kuartal III", "BBRI"),
        ("BBCA Gelar Rights Issue Rp 5 Triliun", "BBCA"),
        ("BBNI Akuisisi Bank Digital, Saham Menguat", "BBNI"),
        ("Direktur BIRD Borong Saham BIRD Senilai Rp 1 Miliar", "BIRD"),
    ):
        out = tb.badges(head, insight, {t: "A"})
        assert set(out) <= allowed, (head, out)
        assert out == ["[Paywall]"], (head, out)
        for banned in ("DIVIDEN", "LABA/LK", "RIGHTS ISSUE/PP", "M&A", "INSIDER"):
            assert not any(banned in b for b in out)


def test_ac3_verifier_is_out_of_family_logged_capped_and_fails_closed(monkeypatch):
    tv = importlib.import_module("newscrawler.core.ticker_verifier")
    guide = GUIDE_PATH.read_text(encoding="utf-8")
    u = _universe()
    calls, usage_rows, spent = [], [], [0.0]
    reply = {"mode": "ok", "text": json.dumps({"label": "about", "why": "x"})}

    def complete(prompt: str) -> Completion:
        calls.append(prompt)
        if reply["mode"] == "error":
            raise RuntimeError("502 bad gateway")
        if reply["mode"] == "timeout":
            raise TimeoutError("request timed out")
        if reply["mode"] == "cut":
            return Completion(reply["text"], 200, 200, cut_at=200)
        return Completion(reply["text"], 200, 12)

    def make(model="qwen3.8-flash", guide_text=guide):
        return tv.TickerVerifier(
            model=model, guide_text=guide_text, complete_fn=complete,
            log_usage=lambda *row: usage_rows.append(row),
            get_daily_spend=lambda api_name: spent[0], daily_cap_usd=1.0, universe=u,
        )

    assert tv.FROZEN_PROMPT_SHA256 == json.loads(FROZEN_PATH.read_text(encoding="utf-8"))["verifier_prompt_sha256"]
    for bad in ("deepseek-v4-flash", "DeepSeek-Chat", "glm-5.3-flash", "GLM-5.2"):
        with pytest.raises(ValueError):
            make(model=bad)
    with pytest.raises(ValueError):
        make(guide_text=guide + "\nextra rule")

    v = make()
    amb = ("BCA Dukung Djampi Jawi, Transaksi Bisnis Jamu Naik 15%",
           "Jakarta - PT Bank Central Asia Tbk (BBCA) mendukung UMKM jamu di Yogyakarta.", "BBCA")

    # Clear bands take no call.
    d = v.decide("Saham BBCA Menguat 2 Persen Usai Rilis Kinerja",
                 "Jakarta - PT Bank Central Asia Tbk (BBCA) membukukan pertumbuhan kredit.", "BBCA")
    assert (d.route, d.tier, d.band) == ("alert", "A", "clear_A") and calls == []

    d = v.decide(*amb)
    assert (d.route, d.tier, d.band) == ("alert", "A", "ambiguous")
    assert len(calls) == 1 and d.evidence[-1] == "verifier:qwen3.8-flash:about"
    assert usage_rows[-1][0] == "ticker-verify:qwen3.8-flash" and usage_rows[-1][3] > 0

    reply["text"] = json.dumps({"label": "not_about", "why": "x"})
    d = v.decide(*amb)
    assert d.route == "digest" and d.tier != "A" and d.evidence[-1] == "verifier:qwen3.8-flash:not_about"

    for mode, text in (("error", ""), ("timeout", ""), ("ok", "this is not json"), ("cut", json.dumps({"label": "about"}))):
        reply["mode"], reply["text"] = mode, text
        d = v.decide(*amb)
        assert d.route == "digest" and d.tier != "A", mode
        assert any(e.startswith("verifier:qwen3.8-flash:") for e in d.evidence), mode

    # Exhausted daily cap: no call, digest.
    reply["mode"], reply["text"] = "ok", json.dumps({"label": "about", "why": "x"})
    n_before = len(calls)
    spent[0] = 1.0
    d = v.decide(*amb)
    assert len(calls) == n_before and d.route == "digest" and d.tier != "A"

    # The real client sends qwen3.8-flash with thinking off, temperature 0, JSON mode.
    sent = {}

    class _Resp:
        class _Choice:
            class message:
                content = json.dumps({"label": "about"})
            finish_reason = "stop"

        choices = [_Choice()]

        class usage:
            prompt_tokens, completion_tokens = 100, 5

    class _FakeOpenAI:
        def __init__(self, **kw):
            self.chat = self
            self.completions = self

        def create(self, **kw):
            sent.update(kw)
            return _Resp()

    import openai
    monkeypatch.setattr(openai, "OpenAI", _FakeOpenAI)
    client = tv.SumoPodVerifierClient("qwen3.8-flash", "key", "https://example.invalid/v1")
    out = client.complete("prompt")
    assert out.input_tokens == 100 and out.cut_at is None
    assert sent["model"] == "qwen3.8-flash" and sent["temperature"] == 0
    assert sent["extra_body"] == {"enable_thinking": False}
    assert sent["response_format"] == {"type": "json_object"}
    with pytest.raises(ValueError):
        tv.SumoPodVerifierClient("deepseek-v4-flash", "key", None)


def test_ac4_heldout_window_frozen_draw_guard_and_lb_recall_gate(tmp_path):
    ho = _load_module("ticker_t2_heldout", HELDOUT_SCRIPT)
    from datetime import datetime, timedelta, timezone

    wib = timezone(timedelta(hours=7))
    assert ho.HELDOUT_PATH == ROOT / "data" / "ticker_eval" / "t2_heldout_20261207.json"
    assert ho.in_heldout_window(20261130, None) is False
    assert ho.in_heldout_window(20261201, None) is True
    assert ho.in_heldout_window(20261201, datetime(2026, 12, 1, 8, 0, tzinfo=wib)) is True
    assert ho.in_heldout_window(20261201, datetime(2026, 11, 30, 23, 0, tzinfo=wib)) is False
    assert ho.in_heldout_window(20261130, datetime(2026, 12, 1, 8, 0, tzinfo=wib)) is False

    precision_pool = [(600000 + i, "BBCA") for i in range(400)] + [(900000 + i, "TLKM") for i in range(30)]
    recall_pool = precision_pool + [(700000 + i, "BBRI") for i in range(500)]
    target = tmp_path / "t2_heldout_20261207.json"
    payload = ho.freeze_heldout(target, precision_pool, recall_pool, seed=20261207, max_sitemap_id=899999)
    raw = target.read_text(encoding="utf-8")
    on_disk = json.loads(raw)
    assert on_disk == payload
    assert on_disk["max_sitemap_id"] == 899999 and on_disk["seed"] == 20261207
    p_keys = [tuple(k) for k in on_disk["precision"]["keys"]]
    r_keys = [tuple(k) for k in on_disk["recall"]["keys"]]
    assert len(p_keys) == 300 and len(r_keys) == 200
    assert all(sid <= 899999 for sid, _ in p_keys + r_keys)

    # Exit 2 on overwrite unless --out; bytes untouched.
    with pytest.raises(SystemExit) as exc:
        ho.freeze_heldout(target, precision_pool, recall_pool, seed=20261207, max_sitemap_id=899999)
    assert exc.value.code == 2
    assert target.read_text(encoding="utf-8") == raw
    alt = tmp_path / "alt.json"
    ho.freeze_heldout(target, precision_pool, recall_pool, seed=20261207, max_sitemap_id=899999, out=alt)
    assert alt.exists() and target.read_text(encoding="utf-8") == raw

    # Gate on Wilson LB and recall, never a failure count.
    assert list(inspect.signature(ho.heldout_gate).parameters) == ["wilson_lb", "recall"]
    assert ho.heldout_gate(0.95, 0.75) == "PASS"
    assert ho.heldout_gate(0.9499, 0.99) == "FAIL"
    assert ho.heldout_gate(0.99, 0.7499) == "FAIL"
    assert ho.PRECISION_N == 300 and ho.MAX_USD == 0.50

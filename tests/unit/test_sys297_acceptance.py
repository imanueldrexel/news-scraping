"""SYS-297 (#610): unit acceptance tests for ticker_e4_search.py (AC1, AC2, AC3)."""
import importlib.util
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from newscrawler.core.extraction_provider import Completion, ProviderTransientError

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "experiments" / "ticker_e4_search.py"
EXPERIMENTS_DIR = REPO_ROOT / "scripts" / "experiments"
WIB = timezone(timedelta(hours=7))


def _load_search():
    assert SCRIPT_PATH.is_file(), f"Missing {SCRIPT_PATH}"
    if str(EXPERIMENTS_DIR) not in sys.path:
        sys.path.insert(0, str(EXPERIMENTS_DIR))
    spec = importlib.util.spec_from_file_location("ticker_e4_search", SCRIPT_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_item(mod, sid, ticker, headline, body, hours_offset=0, source="KONTAN", company="PT Test Tbk"):
    return mod.StoryItem(
        sitemap_id=sid,
        source=source,
        ticker=ticker,
        published_at=datetime(2026, 11, 10, 9, 0, tzinfo=WIB) + timedelta(hours=hours_offset),
        headline=headline,
        body=body,
        aliases=(),
        company=company,
    )


def test_ac1_recurring_series_detector():
    mod = _load_search()

    recurring = [
        "Prediksi Harga Emas Antam Senin 16 November 2026",
        "Harga Emas Antam Hari Ini, Jumat 13 November 2026: Merosot",
        "Harga Buyback Emas Antam Naik Rp 10.000 per Gram",
        "Harga Perak Antam (ANTM) Kamis 19 November 2026: Ambruk",
        "Arah Harga Emas Antam (ANTM) Diterawang: Balik Arah",
        "Harga Emas Antam Logam Mulia Hari Ini (27/11): Tak Bergerak di Rp 2.514.000 Per Gram",
    ]
    corporate = [
        "Dividen Antam (ANTM) Bisa Tembus 80%, Potensi Cuan Sahamnya 54%",
        "Laba ANTM Melonjak 47,9% hingga September 2026, Simak Prospeknya",
        "Semen Indonesia (SMGR) Umumkan Buyback Saham, Siapkan Dana Rp 250 Miliar",
        "JSMR Merger Dua Anak Usaha ke Jasamarga Transjawa Tol",
        "BEI Suspensi Saham ABCD Mulai Sesi I Hari Ini",
        "Antam Catat Laba Bersih Melonjak Ditopang Harga Emas",
    ]

    for h in recurring:
        assert mod.is_recurring_series(h) is True, f"Expected recurring=True for {h!r}"
    for h in corporate:
        assert mod.is_recurring_series(h) is False, f"Expected recurring=False for {h!r}"


def test_ac2_out_of_family_judge_validation_fail_closed_and_eval_logging():
    mod = _load_search()

    for bad in ("deepseek-v4-flash", "DeepSeek-chat", "glm-5.3-flash", "GLM-4", ""):
        with pytest.raises(ValueError):
            mod.validate_judge_model(bad)

    assert mod.validate_judge_model("qwen3.8-flash") == "qwen3.8-flash"

    # Verify client request parameters (temperature=0, json_object, enable_thinking=False)
    fake_openai = MagicMock()
    fake_openai.chat.completions.create.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content='{"verdict": "same_story", "reason": "ok"}'),
                                 finish_reason="stop")],
        usage=SimpleNamespace(prompt_tokens=100, completion_tokens=20),
    )
    client = mod.SumoPodSameStoryClient("qwen3.8-flash", api_key="k", base_url="http://x", client=fake_openai)
    comp = client.complete("prompt text")
    assert comp.text == '{"verdict": "same_story", "reason": "ok"}'
    call_kwargs = fake_openai.chat.completions.create.call_args.kwargs
    assert call_kwargs["model"] == "qwen3.8-flash"
    assert call_kwargs["temperature"] == 0
    assert call_kwargs["response_format"] == {"type": "json_object"}
    assert call_kwargs["extra_body"] == {"enable_thinking": False}

    # Verify fail-closed behavior and eval: usage logging
    a = _make_item(mod, 1, "BBCA", "BBCA Bagi Dividen Rp 250", "RUPS BBCA menyetujui dividen interim.")
    b = _make_item(mod, 2, "BBCA", "Dividen Interim BBCA Cair Bulan Depan", "Pemegang saham BBCA dapat dividen.")
    usage_calls = []

    def log_usage(api_name, in_tok, out_tok, usd):
        usage_calls.append((api_name, in_tok, out_tok, usd))

    # 1) Valid same_story
    judge_ok = mod.SameStoryJudge("qwen3.8-flash", lambda p: Completion('{"verdict": "same_story", "reason": "one event"}', 120, 15), log_usage)
    dec_ok = judge_ok.judge_pair(a, b)
    assert dec_ok.verdict == "same_story"
    assert dec_ok.failed_closed is False
    assert usage_calls and all(api.startswith("eval:") for api, *_ in usage_calls)
    assert usage_calls[0][0] == "eval:qwen3.8-flash"

    # 2) API error / timeout / bad JSON / unknown verdict / cut_at -> fail closed to different_story
    fail_fns = [
        lambda p: (_ for _ in ()).throw(ProviderTransientError("network down")),
        lambda p: (_ for _ in ()).throw(TimeoutError("timed out")),
        lambda p: Completion("not valid json", 50, 10),
        lambda p: Completion('{"verdict": "maybe", "reason": "unsure"}', 50, 10),
        lambda p: Completion('{"verdict": "same_story"}', 50, 200, cut_at=200),
    ]
    for fn in fail_fns:
        judge_fail = mod.SameStoryJudge("qwen3.8-flash", fn, log_usage)
        dec = judge_fail.judge_pair(a, b)
        assert dec.verdict == "different_story"
        assert dec.failed_closed is True


def test_ac3_select_winner_scoring_freeze_and_overwrite_refusal(tmp_path):
    mod = _load_search()
    import ticker_e4_stories as e4

    # 1) Scoring matches ticker_e4_stories Kish-n_eff Wilson CI when merges are a subset of M
    p_keys = [("T", i, i + 100) for i in range(1, 201)]
    r_keys = [("T", i, i + 500) for i in range(1, 201)]
    verdicts = {k: ("same" if idx < 160 else "different") for idx, k in enumerate(p_keys)}
    verdicts.update({k: ("same" if idx < 80 else "different") for idx, k in enumerate(r_keys)})
    merged_m_only = set(p_keys[:155])  # 155/155 same in M

    res_search = mod.score_arm("arm_a", p_keys, r_keys, merged_m_only, verdicts, pop_merged=400, pop_unmerged=1600)
    res_orig = e4.score_config(p_keys, r_keys, merged_m_only, verdicts, pop_merged=400, pop_unmerged=1600)
    assert res_search["wilson_lb"] == pytest.approx(res_orig["wilson_lb"], abs=1e-9)
    assert res_search["recall"] == pytest.approx(res_orig["recall"], abs=1e-9)
    assert res_search["recall_ci"] == pytest.approx(res_orig["recall_ci"], abs=1e-9)
    assert res_search["n_eff"] == pytest.approx(res_orig["n_eff"], abs=1e-9)

    # 2) Arm B skips LLM judge on recurring-series pairs (split) and MinHash >= 0.80 pairs (merge)
    shared_body = " ".join(f"kata{i} saham emiten resmi umumkan proyek baru hari ini" for i in range(40))
    antm_a = _make_item(mod, 10, "ANTM", "Harga Emas Antam Hari Ini Naik", shared_body)
    antm_b = _make_item(mod, 11, "ANTM", "Harga Emas Antam Hari Ini Turun", shared_body, hours_offset=2)
    syn_a = _make_item(mod, 12, "BBCA", "BBCA Catat Rekor Kredit Baru", shared_body)
    syn_b = _make_item(mod, 13, "BBCA", "Kredit BBCA Tumbuh Pesat Kuartal Ini", shared_body, hours_offset=1)
    corp_a = _make_item(mod, 14, "TLKM", "TLKM Gelar RUPS Tahunan", "RUPS menyetujui pembagian dividen tunai.")
    corp_b = _make_item(mod, 15, "TLKM", "Dividen TLKM Disepakati Pemegang Saham", "Emiten telekomunikasi tetapkan rasio dividen.", hours_offset=3)

    pairs = {
        ("ANTM", 10, 11): (antm_a, antm_b),
        ("BBCA", 12, 13): (syn_a, syn_b),
        ("TLKM", 14, 15): (corp_a, corp_b),
    }
    judged_keys = []

    def fake_judge_pair(key, item_a, item_b):
        judged_keys.append(key)
        return mod.JudgeDecision("same_story", "same corporate event", False)

    arm_b_merged, arm_b_stats = mod.run_arm_b(pairs, list(pairs.keys()), fake_judge_pair)
    assert ("ANTM", 10, 11) not in arm_b_merged
    assert ("BBCA", 12, 13) in arm_b_merged
    assert ("TLKM", 14, 15) in arm_b_merged
    assert judged_keys == [("TLKM", 14, 15)]
    assert arm_b_stats["skipped_recurring"] == 1
    assert arm_b_stats["fastpath_syndication"] == 1
    assert arm_b_stats["llm_calls"] == 1

    # 3) select_winner requires LB >= 0.90 and recall >= 0.70; writes freeze file only on PASS; refuses overwrite without --out
    fail_results = [
        {"arm": "arm_a", "wilson_lb": 0.89, "recall": 0.80},
        {"arm": "arm_b", "wilson_lb": 0.95, "recall": 0.69},
    ]
    assert mod.select_winner(fail_results) is None

    pass_results = [
        {"arm": "arm_a", "wilson_lb": 0.91, "recall": 0.75},
        {"arm": "arm_b", "wilson_lb": 0.94, "recall": 0.78},
    ]
    winner = mod.select_winner(pass_results)
    assert winner is not None and winner["arm"] == "arm_b"

    freeze_path = tmp_path / "e4_t4_frozen.json"
    mod.write_t4_frozen(freeze_path, winner, {"seed": 20261207, "draw": "e4_dev_20261207.json",
                                              "guide_sha256": mod.GUIDE_SHA256})
    frozen = json.loads(freeze_path.read_text(encoding="utf-8"))
    assert frozen["arm"] == "arm_b"
    assert frozen["model"] == "qwen3.8-flash"
    assert frozen["prompt_sha256"]
    assert frozen["recurring_series_regex"]
    assert frozen["fail_closed_rule"] == "different_story"

    with pytest.raises(SystemExit) as exc:
        mod.write_t4_frozen(freeze_path, winner, {"seed": 20261207, "draw": "e4_dev_20261207.json",
                                                  "guide_sha256": mod.GUIDE_SHA256})
    assert exc.value.code == 2

    alt_path = tmp_path / "alt_frozen.json"
    mod.write_t4_frozen(freeze_path, winner, {"seed": 20261207, "draw": "e4_dev_20261207.json",
                                              "guide_sha256": mod.GUIDE_SHA256}, out=alt_path)
    assert alt_path.is_file()

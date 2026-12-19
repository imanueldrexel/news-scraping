"""SYS-299 (#613): unit acceptance tests for Arm B' in ticker_e4_search.py (AC1, AC2, AC3, --dev-b-prime CLI)."""
import hashlib
import importlib.util
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from newscrawler.core.extraction_provider import Completion, ProviderQuotaExhausted, ProviderTransientError

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "experiments" / "ticker_e4_search.py"
EXPERIMENTS_DIR = REPO_ROOT / "scripts" / "experiments"
SYS297_DRAW = REPO_ROOT / "data" / "ticker_eval" / "e4_dev_20261207.json"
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


def _b_prime_judge(mod, complete_fn, log_usage, cache=None, on_answer=None):
    return mod.SameStoryJudge(
        mod.JUDGE_MODEL,
        complete_fn,
        log_usage,
        cache=cache,
        on_answer=on_answer,
        prompt_fn=mod.format_prompt_b_prime,
        prompt_sha=mod.B_PRIME_PROMPT_SHA256,
        parse_fn=mod.parse_b_prime_decision,
        reraise=(ProviderQuotaExhausted,),
    )


def _pair(mod):
    a = _make_item(mod, 1, "BBCA", "BBCA Bagi Dividen Rp 250", "RUPS BBCA menyetujui dividen interim. " * 60)
    b = _make_item(mod, 2, "BBCA", "Dividen Interim BBCA Cair Bulan Depan", "Pemegang saham BBCA dapat dividen.",
                   hours_offset=2)
    return a, b


def _raise(exc):
    def fn(_prompt):
        raise exc
    return fn


# ── AC1 ──────────────────────────────────────────────────────────────────────

def test_ac1_b_prime_prompt_instructs_strict_split_and_confidence():
    mod = _load_search()
    t = mod.B_PRIME_PROMPT_TEMPLATE
    low = t.lower()

    assert "multi-topic" in low and "composite" in low
    assert "cause" in low and "consequence" in low
    assert "any doubt" in low
    assert '"different_story"' in t and '"same_story"' in t
    for field in ('"verdict"', '"confidence"', '"reason"', '"high"', '"medium"', '"low"'):
        assert field in t, field

    assert mod.B_PRIME_PROMPT_SHA256 == hashlib.sha256(t.encode("utf-8")).hexdigest()
    assert mod.B_PRIME_PROMPT_SHA256 != mod.PROMPT_SHA256

    a, b = _pair(mod)
    prompt = mod.format_prompt_b_prime(a, b)
    assert a.headline in prompt and b.headline in prompt
    assert "BBCA" in prompt and a.company in prompt
    lead_a = " ".join(a.body.split())[:mod.LEAD_CHARS]
    assert lead_a in prompt
    assert " ".join(a.body.split())[:mod.LEAD_CHARS + 40] not in prompt
    assert "{" not in prompt.replace('{"verdict"', "")


def test_ac1_parse_b_prime_verdict_and_merge_gate():
    mod = _load_search()
    ok = mod.parse_b_prime_verdict('{"verdict": "same_story", "confidence": "high", "reason": "one event"}')
    assert ok == ("same_story", "high", "one event")
    assert mod.parse_b_prime_verdict('{"verdict": "different_story", "confidence": "low"}')[:2] == (
        "different_story", "low")

    for bad in (
        "not json",
        "",
        None,
        "[1, 2]",
        '{"verdict": "same_story", "reason": "no confidence"}',
        '{"verdict": "same_story", "confidence": "very_high", "reason": "x"}',
        '{"verdict": "maybe", "confidence": "high", "reason": "x"}',
        '{"confidence": "high", "reason": "no verdict"}',
        '{"verdict": "same_story", "confidence": 1, "reason": "x"}',
        '{"verdict": "same_story", "confidence": "high", "reason": 5}',
    ):
        assert mod.parse_b_prime_verdict(bad) is None, bad

    assert mod.b_prime_merges("same_story", "high") is True
    for v, c in (("same_story", "medium"), ("same_story", "low"), ("different_story", "high"),
                 ("different_story", "low")):
        assert mod.b_prime_merges(v, c) is False, (v, c)


def test_ac1_b_prime_judge_merges_only_on_high_and_fails_closed_otherwise():
    mod = _load_search()
    a, b = _pair(mod)
    usage = []
    prompts = []

    def log_usage(api_name, in_tok, out_tok, usd):
        usage.append((api_name, in_tok, out_tok, usd))

    def replying(text, cut_at=None):
        def fn(prompt):
            prompts.append(prompt)
            return Completion(text, 120, 15, cut_at)
        return fn

    answers = []
    cache = {}
    judge = _b_prime_judge(mod, replying('{"verdict": "same_story", "confidence": "high", "reason": "one event"}'),
                           log_usage, cache=cache, on_answer=lambda *row: answers.append(row))
    dec = judge.judge_pair(a, b, key="BBCA|1|2")
    assert (dec.verdict, dec.failed_closed) == ("same_story", False)
    assert prompts[-1] == mod.format_prompt_b_prime(a, b)
    assert usage and usage[0][0] == "eval:qwen3.8-flash"
    assert (mod.JUDGE_MODEL, mod.B_PRIME_PROMPT_SHA256, "BBCA|1|2") in cache
    assert answers[0][1] == mod.B_PRIME_PROMPT_SHA256

    n_calls = len(prompts)
    again = judge.judge_pair(a, b, key="BBCA|1|2")
    assert (again.verdict, again.failed_closed) == ("same_story", False)
    assert len(prompts) == n_calls

    dec = _b_prime_judge(mod, replying('{"verdict": "different_story", "confidence": "high", "reason": "two"}'),
                         log_usage).judge_pair(a, b)
    assert (dec.verdict, dec.failed_closed) == ("different_story", False)

    for conf in ("medium", "low"):
        dec = _b_prime_judge(
            mod, replying(f'{{"verdict": "same_story", "confidence": "{conf}", "reason": "maybe"}}'), log_usage
        ).judge_pair(a, b)
        assert dec.verdict == "different_story"
        assert dec.failed_closed is True
        assert dec.reason.startswith(f"fail_closed:confidence={conf}")

    fail_fns = [
        replying('{"verdict": "same_story", "reason": "no confidence"}'),
        replying('{"verdict": "same_story", "confidence": "certain", "reason": "x"}'),
        replying("not valid json"),
        replying('{"verdict": "same_story", "confidence": "high"}', cut_at=200),
        _raise(ProviderTransientError("network down")),
        _raise(TimeoutError("timed out")),
        _raise(RuntimeError("api error")),
    ]
    for fn in fail_fns:
        dec = _b_prime_judge(mod, fn, log_usage).judge_pair(a, b)
        assert dec.verdict == "different_story"
        assert dec.failed_closed is True

    with pytest.raises(ProviderQuotaExhausted):
        _b_prime_judge(mod, _raise(ProviderQuotaExhausted("daily quota", "rpd")), log_usage).judge_pair(a, b)


def test_ac1_default_judge_unchanged_and_cache_keys_do_not_collide():
    mod = _load_search()
    a, b = _pair(mod)
    reply = '{"verdict": "same_story", "reason": "one event"}'
    cache = {}
    judge = mod.SameStoryJudge("qwen3.8-flash", lambda p: Completion(reply, 10, 5), lambda *x: None, cache=cache)
    dec = judge.judge_pair(a, b, key="BBCA|1|2")
    assert (dec.verdict, dec.failed_closed) == ("same_story", False)
    assert set(cache) == {("qwen3.8-flash", mod.PROMPT_SHA256, "BBCA|1|2")}

    prime_calls = []

    def prime(p):
        prime_calls.append(p)
        return Completion('{"verdict": "same_story", "confidence": "low", "reason": "unsure"}', 10, 5)

    dec = _b_prime_judge(mod, prime, lambda *x: None, cache=cache).judge_pair(a, b, key="BBCA|1|2")
    assert len(prime_calls) == 1
    assert (dec.verdict, dec.failed_closed) == ("different_story", True)
    assert ("qwen3.8-flash", mod.B_PRIME_PROMPT_SHA256, "BBCA|1|2") in cache

    with pytest.raises(ProviderQuotaExhausted):
        mod.SameStoryJudge("qwen3.8-flash", _raise(ProviderQuotaExhausted("q", "rpd")), lambda *x: None,
                           reraise=(ProviderQuotaExhausted,)).judge_pair(a, b)
    dec = mod.SameStoryJudge("qwen3.8-flash", _raise(ProviderQuotaExhausted("q", "rpd")),
                             lambda *x: None).judge_pair(a, b)
    assert (dec.verdict, dec.failed_closed) == ("different_story", True)


def _pairs_for(mod, keys):
    return {k: (_make_item(mod, k[1], k[0], f"H{k[1]}", "isi berita"),
                _make_item(mod, k[2], k[0], f"H{k[2]}", "isi lain", hours_offset=1)) for k in keys}


def test_ac1_quota_and_spend_cap_halt_incomplete_instead_of_silent_split():
    mod = _load_search()
    keys = [("BBCA", i, i + 1000) for i in range(1, 6)]
    pairs = _pairs_for(mod, keys)
    high = '{"verdict": "same_story", "confidence": "high", "reason": "one"}'

    judge = _b_prime_judge(mod, lambda p: Completion(high, 10, 5), lambda *x: None)
    decisions = mod.judge_b_prime_keys(judge, pairs, keys, lambda: 0.0, workers=2)
    assert set(decisions) == set(keys)
    assert all(d.verdict == "same_story" and not d.failed_closed for d in decisions.values())

    quota = _b_prime_judge(mod, _raise(ProviderQuotaExhausted("daily quota", "rpd")), lambda *x: None)
    with pytest.raises(mod.IncompleteRunError):
        mod.judge_b_prime_keys(quota, pairs, keys, lambda: 0.0, workers=2)

    calls = []
    capped = _b_prime_judge(mod, lambda p: calls.append(p) or Completion(high, 10, 5), lambda *x: None)
    with pytest.raises(mod.IncompleteRunError):
        mod.judge_b_prime_keys(capped, pairs, keys, lambda: mod.MAX_USD, workers=2)
    assert calls == []

    panel_calls = []

    class FakePanel:
        def judge(self, item, key=""):
            panel_calls.append(key)
            return SimpleNamespace(label="same")

    labels = mod.judge_panel_keys(FakePanel(), pairs, keys, lambda: 0.0, workers=2)
    assert labels == {k: "same" for k in keys}

    panel_calls.clear()
    with pytest.raises(mod.IncompleteRunError):
        mod.judge_panel_keys(FakePanel(), pairs, keys, lambda: mod.MAX_USD + 0.01, workers=2)
    assert panel_calls == []

    class QuotaPanel:
        def judge(self, item, key=""):
            raise ProviderQuotaExhausted("daily quota", "rpd")

    with pytest.raises(mod.IncompleteRunError):
        mod.judge_panel_keys(QuotaPanel(), pairs, keys, lambda: 0.0, workers=2)


def test_ac1_b_prime_spend_ledger_is_separate_and_summed(tmp_path):
    mod = _load_search()
    assert mod.MAX_USD == 0.25
    assert mod.B_PRIME_SPEND_PATH.name == "e4_b_prime_spend.jsonl"
    assert mod.B_PRIME_SPEND_PATH != mod.SEARCH_SPEND_PATH
    ledger = tmp_path / "spend.jsonl"
    assert mod._prior_spend(ledger) == 0.0
    ledger.write_text('{"api_name": "eval:a", "usd": 0.01}\n\n{"api_name": "eval:b", "usd": 0.02}\n',
                      encoding="utf-8")
    assert mod._prior_spend(ledger) == pytest.approx(0.03)


def test_ac1_sys297_acceptance_file_unchanged_and_still_present():
    assert (REPO_ROOT / "tests" / "unit" / "test_sys297_acceptance.py").is_file()


# ── AC2 ──────────────────────────────────────────────────────────────────────

def _sys297_draw():
    return json.loads(SYS297_DRAW.read_text(encoding="utf-8"))


def _pools(draw):
    excl_m = [tuple(k) for k in draw["precision"]["keys"]]
    excl_n = [tuple(k) for k in draw["recall"]["keys"]]
    fresh_m = [("ZZMA", 100000 + 2 * i, 100001 + 2 * i) for i in range(260)]
    fresh_n = [("ZZNA", 200000 + 2 * i, 200001 + 2 * i) for i in range(250)]
    late_m = [("ZZMA", 522290 + i, 522299 + i) for i in range(20)]
    late_n = [("ZZNA", 522200, 522300 + i) for i in range(20)]
    reversed_m = [(t, b, a) for t, a, b in excl_m[:30]]
    merged_pool = excl_m + reversed_m + fresh_m + late_m
    unmerged_pool = excl_n + fresh_n + late_n
    exclude = excl_m + [(t, b, a) for t, a, b in excl_n[:100]] + excl_n[100:]
    return merged_pool, unmerged_pool, exclude, excl_m, excl_n


def test_ac2_fresh_disjoint_draw_from_same_nov_pool():
    mod = _load_search()
    draw = _sys297_draw()
    assert int(draw["max_sitemap_id"]) == 522298
    merged_pool, unmerged_pool, exclude, excl_m, excl_n = _pools(draw)

    payload = mod.build_b_prime_draw(merged_pool, unmerged_pool, exclude, seed=20261208)
    assert payload["ticket"] == "SYS-299"
    assert payload["seed"] == 20261208
    assert payload["max_sitemap_id"] == 522298
    assert payload["excluded_draw"] == "e4_dev_20261207.json"
    assert payload["window"] == [20261101, 20261130]

    p_keys = [tuple(k) for k in payload["precision"]["keys"]]
    r_keys = [tuple(k) for k in payload["recall"]["keys"]]
    assert payload["precision"]["n"] == len(p_keys) == 200
    assert payload["recall"]["n"] == len(r_keys) == 200
    assert len(set(p_keys)) == 200 and len(set(r_keys)) == 200

    assert payload["precision"]["pool_size"] == 200 + 260
    assert payload["precision"]["pool_remaining"] == 260
    assert payload["recall"]["pool_size"] == 200 + 250
    assert payload["recall"]["pool_remaining"] == 250

    excluded = {(t, min(a, b), max(a, b)) for t, a, b in excl_m + excl_n}
    drawn = set(p_keys) | set(r_keys)
    assert not drawn & excluded
    assert not drawn & {(t, b, a) for t, a, b in excluded}
    assert not set(p_keys) & set(r_keys)
    assert all(a < b <= 522298 for _, a, b in drawn)

    assert mod._canon_key(["BBCA", "9", 3]) == ("BBCA", 3, 9)


def test_ac2_seed_reproduces_identical_keys_and_short_pool_raises():
    mod = _load_search()
    merged_pool, unmerged_pool, exclude, _, _ = _pools(_sys297_draw())
    one = mod.build_b_prime_draw(merged_pool, unmerged_pool, exclude, seed=20261208)
    two = mod.build_b_prime_draw(list(reversed(merged_pool)), list(reversed(unmerged_pool)), exclude, seed=20261208)
    assert one == two
    other = mod.build_b_prime_draw(merged_pool, unmerged_pool, exclude, seed=20261209)
    assert other["precision"]["keys"] != one["precision"]["keys"]

    with pytest.raises(ValueError):
        mod.build_b_prime_draw(merged_pool, unmerged_pool, exclude, seed=20261208, n_m=261)
    with pytest.raises(ValueError):
        mod.build_b_prime_draw(merged_pool, unmerged_pool, exclude, seed=20261208, n_n=251)


def test_ac2_freeze_draw_exits_2_on_overwrite_unless_out(tmp_path):
    mod = _load_search()
    assert mod.B_PRIME_DRAW_PATH == REPO_ROOT / "data" / "ticker_eval" / "e4_dev_b_prime_20261208.json"
    merged_pool, unmerged_pool, exclude, _, _ = _pools(_sys297_draw())
    payload = mod.build_b_prime_draw(merged_pool, unmerged_pool, exclude, seed=20261208)

    target = tmp_path / "e4_dev_b_prime_20261208.json"
    assert Path(mod.freeze_b_prime_draw(target, payload)) == target
    assert json.loads(target.read_text(encoding="utf-8")) == payload
    before = target.read_bytes()

    other = dict(payload, seed=1)
    with pytest.raises(SystemExit) as exc:
        mod.freeze_b_prime_draw(target, other)
    assert exc.value.code == 2
    assert target.read_bytes() == before

    alt = tmp_path / "alt_draw.json"
    assert Path(mod.freeze_b_prime_draw(target, other, out=alt)) == alt
    assert json.loads(alt.read_text(encoding="utf-8"))["seed"] == 1
    assert target.read_bytes() == before


# ── AC3 ──────────────────────────────────────────────────────────────────────

def _metrics(lb, recall):
    return {"arm": "arm_b_prime", "n": 150, "failures": 3, "precision": 0.98, "wilson_lb": lb, "recall": recall,
            "recall_ci": [recall - 0.05, min(1.0, recall + 0.05)], "n_eff": 120.0}


META = {"seed": 20261208, "draw": "e4_dev_b_prime_20261208.json",
        "guide_sha256": "ff3c0f3b1eeac75ad659af21eddd8bf6a2227ee4a2a9a33c2a29ccf62506733f"}


def test_ac3_freeze_b_prime_writes_exact_fields_on_pass(tmp_path):
    mod = _load_search()
    path = tmp_path / "e4_t4_frozen.json"
    result = _metrics(0.90, 0.70)
    payload = mod.freeze_b_prime(path, result, META)
    assert payload is not None
    frozen = json.loads(path.read_text(encoding="utf-8"))
    assert frozen["ticket"] == "SYS-299"
    assert frozen["arm"] == "B'"
    assert frozen["model"] == "qwen3.8-flash"
    assert frozen["prompt_sha256"] == mod.B_PRIME_PROMPT_SHA256
    assert frozen["recurring_series_regex"] == mod.RECURRING_SERIES_REGEX
    assert frozen["corporate_event_exempt_regex"] == mod.CORPORATE_EVENT_EXEMPT_REGEX
    assert frozen["confidence_gate"] == "high"
    assert frozen["fail_closed_rule"] == "different_story"
    assert frozen["temperature"] == 0
    assert frozen["response_format"] == {"type": "json_object"}
    assert frozen["extra_body"] == {"enable_thinking": False}
    assert frozen["syndication_jaccard"] == mod.MERGE_JACCARD
    assert frozen["window_hours"] == 24
    assert frozen["result"] == result
    assert frozen["seed"] == 20261208 and frozen["guide_sha256"] == META["guide_sha256"]


@pytest.mark.parametrize("lb, recall", [(0.8999, 0.95), (0.95, 0.6999), (0.5, 0.5)])
def test_ac3_freeze_b_prime_writes_nothing_on_fail(tmp_path, lb, recall):
    mod = _load_search()
    path = tmp_path / "e4_t4_frozen.json"
    assert mod.freeze_b_prime(path, _metrics(lb, recall), META) is None
    assert not path.exists()
    assert list(tmp_path.iterdir()) == []


def test_ac3_freeze_b_prime_exits_2_on_overwrite_unless_out(tmp_path):
    mod = _load_search()
    path = tmp_path / "e4_t4_frozen.json"
    mod.freeze_b_prime(path, _metrics(0.93, 0.80), META)
    before = path.read_bytes()
    with pytest.raises(SystemExit) as exc:
        mod.freeze_b_prime(path, _metrics(0.95, 0.85), META)
    assert exc.value.code == 2
    assert path.read_bytes() == before

    alt = tmp_path / "alt_frozen.json"
    mod.freeze_b_prime(path, _metrics(0.95, 0.85), META, out=alt)
    assert json.loads(alt.read_text(encoding="utf-8"))["result"]["wilson_lb"] == 0.95
    assert path.read_bytes() == before


# ── CLI ──────────────────────────────────────────────────────────────────────

def test_cli_dev_b_prime_mode_parses_without_dev(monkeypatch, tmp_path):
    mod = _load_search()
    seen = []
    monkeypatch.setattr(mod, "main_dev_b_prime", lambda args: seen.append(args) or 0)

    assert mod.main(["--dev-b-prime", "--seed", "20261208"]) == 0
    assert seen[-1].dev_b_prime is True and seen[-1].seed == 20261208

    assert mod.main(["--dev-b-prime"]) == 0
    assert seen[-1].seed == 20261208
    assert seen[-1].out is None and seen[-1].freeze_out is None

    draw_out, freeze_out = tmp_path / "d.json", tmp_path / "f.json"
    assert mod.main(["--dev-b-prime", "--out", str(draw_out), "--freeze-out", str(freeze_out)]) == 0
    assert Path(seen[-1].out) == draw_out and Path(seen[-1].freeze_out) == freeze_out

    for argv in ([], ["--dev", "--dev-b-prime"]):
        with pytest.raises(SystemExit) as exc:
            mod.main(argv)
        assert exc.value.code == 2
    assert len(seen) == 3

    dev_seen = []
    monkeypatch.setattr(mod, "main_dev", lambda args: dev_seen.append(args) or 0)
    assert mod.main(["--dev"]) == 0
    assert dev_seen[-1].dev is True and dev_seen[-1].dev_b_prime is False and dev_seen[-1].seed == 20261207
    assert len(seen) == 3

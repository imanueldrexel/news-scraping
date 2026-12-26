"""SYS-299 (#613) regressions for `--dev-b-prime` found by the Interrogate review: S1 spend cap at both boundaries,
S2 draw overwrite and `--out`, S3 credential-free $0 cached rerun, S4 freeze metadata and `_matches_freeze`."""
import functools
import importlib.util
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

import newscrawler.core.constants as consts
import newscrawler.core.extraction_provider as ep
import newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source as ds_mod
import newscrawler.infrastructure.network.clients.sqlalchemy_client as sql_mod
from newscrawler.core.extraction_provider import Completion

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "experiments" / "ticker_e4_search.py"
EXPERIMENTS_DIR = REPO_ROOT / "scripts" / "experiments"
WIB = timezone(timedelta(hours=7))
T0 = datetime(2026, 11, 10, 9, 0, tzinfo=WIB)
PANEL_MODEL = "deepseek-v4-flash"
DRAW_N = 30
SEED = 20261208
HIGH_SAME = json.dumps({"verdict": "same_story", "confidence": "high", "reason": "same"})


def _load_search():
    if str(EXPERIMENTS_DIR) not in sys.path:
        sys.path.insert(0, str(EXPERIMENTS_DIR))
    spec = importlib.util.spec_from_file_location("ticker_e4_search", SCRIPT_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _item(mod, sid, ticker, headline, body, hours):
    return mod.StoryItem(sitemap_id=sid, source="KONTAN" if hours == 0 else "CNBC", ticker=ticker,
                         published_at=T0 + timedelta(hours=hours), headline=headline, body=body, aliases=(),
                         company=f"PT {ticker}")


def _pool(mod, n=DRAW_N + 2):
    items, sid = [], 100
    for i in range(n):
        t = f"M{i:03d}"
        items += [_item(mod, sid, t, f"Dividen Tunai Emiten {t} Disetujui RUPS",
                        f"Artikel pertama A untuk emiten {t} bahas dividen tunai.", 0),
                  _item(mod, sid + 1, t, f"Dividen Tunai Emiten {t} Disetujui Pemegang",
                        f"Laporan kedua B mengenai pembagian laba kepada investor {t}.", 1)]
        sid += 2
    for i in range(n):
        t = f"N{i:03d}"
        items += [_item(mod, sid, t, f"Harga Emas Antam Hari Ini Naik {i}", f"Harga emas hari ini di gerai {i}.", 0),
                  _item(mod, sid + 1, t, f"Kurs Rupiah Hari Ini Sore Melemah {i}",
                        f"Nilai tukar rupiah sore ini di {i}.", 1)]
        sid += 2
    return items


class _Usage:
    def increment_api_call_count(self, *args, **kwargs):
        pass


class _NeverBuilt:
    def __init__(self, *args, **kwargs):
        raise AssertionError("a live client was constructed for a fully cached run")


class _PanelProvider:
    priced = True

    def __init__(self, model_name, *args, **kwargs):
        self.name = model_name

    def complete(self, prompt):
        return Completion(json.dumps({"label": "same", "why": "ok"}), 100, 10)


class _CostlyJudgeClient:
    def __init__(self, *args, **kwargs):
        pass

    def complete(self, prompt):
        return Completion(HIGH_SAME, 100_000, 0)


@pytest.fixture
def env(tmp_path, monkeypatch):
    mod = _load_search()
    items = _pool(mod)
    monkeypatch.setattr(mod, "build_b_prime_draw",
                        functools.partial(mod.build_b_prime_draw, n_m=DRAW_N, n_n=DRAW_N))
    monkeypatch.setattr(mod.e4, "_load_guide", lambda: "guide")
    monkeypatch.setattr(mod.e4, "load_tier_a_items", lambda *a, **k: (items, 0))
    sys297 = tmp_path / "e4_dev_20261207.json"
    sys297.write_text(json.dumps({"max_sitemap_id": 522298, "precision": {"keys": []}, "recall": {"keys": []}}),
                      encoding="utf-8")
    out_dir = tmp_path / "reports"
    out_dir.mkdir()
    paths = SimpleNamespace(
        tmp=tmp_path, out_dir=out_dir, draw=tmp_path / "e4_dev_b_prime_20261208.json",
        frozen=tmp_path / "e4_t4_frozen.json", panel=out_dir / "e4_dev_cache.jsonl",
        judge=out_dir / "e4_search_cache.jsonl", spend=out_dir / "e4_b_prime_spend.jsonl",
    )
    for name, value in (("DRAW_PATH", sys297), ("B_PRIME_DRAW_PATH", paths.draw), ("OUT_DIR", out_dir),
                        ("PANEL_CACHE_PATH", paths.panel), ("SEARCH_CACHE_PATH", paths.judge),
                        ("B_PRIME_SPEND_PATH", paths.spend), ("T4_FROZEN_PATH", paths.frozen),
                        ("SumoPodSameStoryClient", _NeverBuilt)):
        monkeypatch.setattr(mod, name, value)
    monkeypatch.setattr(consts, "OPENAI_API_KEY", "fake-key")
    monkeypatch.setattr(consts, "OPENAI_MODEL", PANEL_MODEL)
    monkeypatch.setattr(ep, "OpenAICompatProvider", _NeverBuilt)
    monkeypatch.setattr(ds_mod, "SQLAlchemyKnowledgeDataSource", lambda *a, **k: _Usage())
    monkeypatch.setattr(sql_mod, "SQLAlchemyClient", lambda *a, **k: None)

    pairs = mod.e4.candidate_pairs(items)
    loosest = min(mod.e4.TITLE_TAUS)
    merged = {k for k, (_, _, sc) in pairs.items() if mod.e4.merges(sc, loosest)}
    draw = mod.build_b_prime_draw(merged, set(pairs) - merged, [], seed=SEED, max_sid=522298)
    other = mod.build_b_prime_draw(merged, set(pairs) - merged, [], seed=SEED + 1, max_sid=522298)
    p_keys = [mod._canon_key(k) for k in draw["precision"]["keys"]]
    all_keys = list(dict.fromkeys(p_keys + [mod._canon_key(k) for k in draw["recall"]["keys"]]))
    judge_keys = [k for k in all_keys if mod._arm_b_route(*pairs[k][:2]) == "judge"]
    assert len(judge_keys) == DRAW_N
    return SimpleNamespace(mod=mod, paths=paths, draw=draw, other=other, p_keys=set(p_keys), all_keys=all_keys,
                           judge_keys=judge_keys)


def _kstr(k):
    return "|".join(map(str, k))


def _seed_caches(env, skip_panel=0, skip_judge=0, prior_usd=None):
    mod, p = env.mod, env.paths
    panel_keys = env.all_keys[skip_panel:]
    p.panel.write_text("".join(
        json.dumps({"judge": j, "key": _kstr(k), "guide_sha256": mod.GUIDE_SHA256,
                    "reply": json.dumps({"label": "same" if k in env.p_keys else "different", "why": "ok"})}) + "\n"
        for k in panel_keys for j in (PANEL_MODEL, mod.e1.GLM_JUDGE)), encoding="utf-8")
    p.judge.write_text("".join(
        json.dumps({"model": mod.JUDGE_MODEL, "prompt_sha256": mod.B_PRIME_PROMPT_SHA256, "key": _kstr(k),
                    "reply": HIGH_SAME}) + "\n"
        for k in env.judge_keys[skip_judge:]), encoding="utf-8")
    if prior_usd is not None:
        p.spend.write_text(json.dumps({"api_name": "eval:qwen3.8-flash", "in": 1, "out": 1, "usd": prior_usd}) + "\n",
                           encoding="utf-8")


def _run(env, *extra):
    return env.mod.main(["--dev-b-prime", "--seed", str(SEED), "--workers", "2", *extra])


def _write(path, payload):
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


@pytest.mark.parametrize("total,new,over", [
    (0.25, 0.0, False),
    (sum([0.01] * 25), 0.0, False),
    (0.2550, 0.0, True),
    (0.2590, 0.0100, True),
    (0.2500001, 0.0000001, True),
    (0.25, 0.01, False),
    (0.10, 0.0, False),
])
def test_s1_over_cap_tolerates_only_zero_spend_float_noise(total, new, over):
    assert _load_search()._over_cap(total, new) is over


def test_s1_cached_keys_bypass_the_cap_and_uncached_keys_hit_it():
    mod = _load_search()
    keys = [("BBCA", i, i + 1000) for i in range(1, 5)]
    pairs = {k: (_item(mod, k[1], k[0], f"H{k[1]}", "isi", 0), _item(mod, k[2], k[0], f"H{k[2]}", "lain", 1))
             for k in keys}
    cache = {(mod.JUDGE_MODEL, mod.B_PRIME_PROMPT_SHA256, _kstr(k)): HIGH_SAME for k in keys}
    calls = []
    judge = mod.SameStoryJudge(mod.JUDGE_MODEL, lambda p: calls.append(p) or Completion(HIGH_SAME, 1, 1),
                               lambda *x: None, cache=cache, prompt_fn=mod.format_prompt_b_prime,
                               prompt_sha=mod.B_PRIME_PROMPT_SHA256, parse_fn=mod.parse_b_prime_decision,
                               reraise=(ep.ProviderQuotaExhausted,))
    decisions = mod.judge_b_prime_keys(judge, pairs, keys, lambda: mod.MAX_USD, workers=2, uncached=set())
    assert set(decisions) == set(keys) and calls == []
    with pytest.raises(mod.IncompleteRunError):
        mod.judge_b_prime_keys(judge, pairs, keys, lambda: mod.MAX_USD, workers=2, uncached={keys[0]})


def test_s1_cached_rerun_at_exactly_the_cap_succeeds_with_zero_calls(env, capsys):
    _write(env.paths.draw, env.draw)
    _seed_caches(env, prior_usd=0.25)
    assert _run(env) == 0
    out = capsys.readouterr().out
    assert "E4 B' VERDICT: PASS" in out and "INCOMPLETE" not in out
    assert json.loads(env.paths.frozen.read_text(encoding="utf-8"))["arm"] == "B'"
    assert len(env.paths.spend.read_text(encoding="utf-8").splitlines()) == 1


def _assert_incomplete(env, capsys, cumulative):
    out = capsys.readouterr().out
    assert "INCOMPLETE" in out and f"cumulative ${cumulative}" in out
    assert "VERDICT" not in out and "FROZEN FOR T4" not in out
    assert not env.paths.frozen.exists()
    assert not list(env.paths.out_dir.glob("e4_b_prime_*.json"))
    return out


def test_s1_judge_batch_crossing_the_cap_halts_incomplete_without_verdict_or_freeze(env, capsys, monkeypatch):
    _write(env.paths.draw, env.draw)
    _seed_caches(env, skip_judge=1, prior_usd=0.249)
    monkeypatch.setattr(ep, "OpenAICompatProvider", _PanelProvider)
    monkeypatch.setattr(env.mod, "SumoPodSameStoryClient", _CostlyJudgeClient)
    assert _run(env) == 2
    assert "overshot after B' judge" in _assert_incomplete(env, capsys, "0.2590")


def test_s1_panel_batch_crossing_the_cap_halts_before_the_judge(env, capsys, monkeypatch):
    _write(env.paths.draw, env.draw)
    _seed_caches(env, skip_panel=1, prior_usd=0.249)
    monkeypatch.setattr(ep, "OpenAICompatProvider", _PanelProvider)
    monkeypatch.setattr(env.mod, "SumoPodSameStoryClient", _CostlyJudgeClient)
    monkeypatch.setattr(env.mod.jp, "_cost", lambda *a: 0.003)
    assert _run(env) == 2
    assert "overshot after panel" in _assert_incomplete(env, capsys, "0.2550")


def test_s1_prior_overshoot_halts_even_a_fully_cached_rerun(env, capsys):
    _write(env.paths.draw, env.draw)
    _seed_caches(env, prior_usd=0.2550)
    assert _run(env) == 2
    _assert_incomplete(env, capsys, "0.2550")


def test_s2_default_draw_from_another_seed_exits_2_and_is_not_touched(env):
    _write(env.paths.draw, env.other)
    before = env.paths.draw.read_bytes()
    with pytest.raises(SystemExit) as exc:
        _run(env)
    assert exc.value.code == 2
    assert env.paths.draw.read_bytes() == before


def test_s2_identical_default_draw_is_reused(env):
    _write(env.paths.draw, env.draw)
    _seed_caches(env)
    before = env.paths.draw.read_bytes()
    assert _run(env) == 0
    assert env.paths.draw.read_bytes() == before


def test_s2_out_overwrites_an_existing_draw_with_the_fresh_one(env):
    alt = env.paths.tmp / "alt_draw.json"
    _write(alt, env.other)
    _write(env.paths.draw, env.other)
    _seed_caches(env)
    assert _run(env, "--out", str(alt)) == 0
    assert json.loads(alt.read_text(encoding="utf-8")) == env.draw
    assert json.loads(env.paths.draw.read_text(encoding="utf-8")) == env.other


def test_s3_fully_cached_rerun_needs_no_key_and_builds_no_client(env, monkeypatch):
    monkeypatch.setattr(consts, "OPENAI_API_KEY", "")
    _write(env.paths.draw, env.draw)
    _seed_caches(env)
    assert _run(env) == 0
    assert not env.paths.spend.exists()


@pytest.mark.parametrize("skip", [{"skip_panel": 1}, {"skip_judge": 1}])
def test_s3_any_uncached_call_still_requires_the_key(env, monkeypatch, skip):
    monkeypatch.setattr(consts, "OPENAI_API_KEY", "")
    _write(env.paths.draw, env.draw)
    _seed_caches(env, **skip)
    with pytest.raises(SystemExit) as exc:
        _run(env)
    assert "OPENAI_API_KEY is required" in str(exc.value.code)


def test_s3_cache_only_judge_halts_rather_than_failing_closed():
    mod = _load_search()
    with pytest.raises(ep.ProviderQuotaExhausted):
        mod._CacheOnlyJudge(mod.JUDGE_MODEL).complete("prompt")


def test_s4_freeze_records_the_out_draw_name(env):
    _seed_caches(env)
    custom = env.paths.tmp / "custom_draw.json"
    assert _run(env, "--out", str(custom)) == 0
    assert json.loads(env.paths.frozen.read_text(encoding="utf-8"))["draw"] == "custom_draw.json"


def test_s4_matches_freeze_compares_the_whole_payload(tmp_path):
    mod = _load_search()
    expected = mod.b_prime_freeze_payload({"wilson_lb": 0.93, "recall": 0.8}, {"seed": 1, "draw": "d.json"})
    path = tmp_path / "frozen.json"
    assert mod._matches_freeze(path, expected) is False
    for text in ("[]", "null", "{not json", "\xff\xfe"):
        path.write_text(text, encoding="latin-1")
        assert mod._matches_freeze(path, expected) is False
    _write(path, dict(expected, arm="WRONG_ARM"))
    assert mod._matches_freeze(path, expected) is False
    _write(path, expected)
    assert mod._matches_freeze(path, expected) is True


def _frozen_payload(env):
    _write(env.paths.draw, env.draw)
    _seed_caches(env)
    assert _run(env) == 0
    return json.loads(env.paths.frozen.read_text(encoding="utf-8"))


def test_s4_matching_default_freeze_is_reused(env):
    _frozen_payload(env)
    before = env.paths.frozen.read_bytes()
    assert _run(env) == 0
    assert env.paths.frozen.read_bytes() == before


@pytest.mark.parametrize("stored", ["tampered", "[]\n", "{broken"])
def test_s4_mismatched_default_freeze_exits_2_and_is_not_touched(env, stored):
    good = _frozen_payload(env)
    text = json.dumps(dict(good, arm="WRONG_ARM")) if stored == "tampered" else stored
    env.paths.frozen.write_text(text, encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        _run(env)
    assert exc.value.code == 2
    assert env.paths.frozen.read_text(encoding="utf-8") == text


def test_s4_freeze_out_is_always_overwritten(env):
    good = _frozen_payload(env)
    alt = env.paths.tmp / "alt_freeze.json"
    _write(alt, dict(good, arm="WRONG_ARM", confidence_gate="low"))
    assert _run(env, "--freeze-out", str(alt)) == 0
    assert json.loads(alt.read_text(encoding="utf-8")) == good

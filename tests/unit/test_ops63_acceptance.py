"""OPS-63 (#543): the moment panel's false-fail rate on script-verified pure multi-outlet anchors."""
import importlib.util
import json
import os
from datetime import datetime, timedelta, timezone

import pytest

from newscrawler.core import judge_panel as jp
from newscrawler.core.extraction_provider import Completion, ProviderTransientError
from tests.unit import test_sys249_acceptance as t249

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "scripts", "experiments", "timeline_panel_anchors.py")
WIB = timezone(timedelta(hours=7))
T0 = datetime(2026, 11, 16, 9, 0, tzinfo=WIB)


def _load():
    assert os.path.exists(SCRIPT), f"OPS-63: missing script {SCRIPT}"
    spec = importlib.util.spec_from_file_location("ops63_panel_anchors", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _body(tag: str, quote: str, n_words: int = 40) -> str:
    own = " ".join(f"{tag}x{i}" for i in range(n_words))
    return f"{own} {quote} {own[::-1]}"


def _quote(tag: str, n: int = 14) -> str:
    return " ".join(f"{tag}q{i}" for i in range(n))


def _row(mod, sid, source, when, tag, quote):
    return mod.te.Row(sid, source, when, f"Judul {tag}", _body(tag, quote), f"Lead {tag}", {1: "Entitas"})


def _cand(mod, cid, rows):
    return mod.Candidate(entity_id=1, entity="Entitas", rows=rows, group_id=f"g{cid}")


def _good(mod, cid, n=2, quote_tokens=14):
    quote = _quote(f"c{cid}", quote_tokens)
    rows = [_row(mod, cid * 100 + i, f"SRC{i}", T0 + timedelta(hours=i), f"c{cid}r{i}", quote) for i in range(n)]
    return _cand(mod, cid, rows)


# ── AC1 ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_ac1_keeps_a_pure_multi_outlet_group_with_its_size_stratum():
    mod = _load()
    cands = [_good(mod, 1, 2), _good(mod, 2, 3), _good(mod, 3, 4), _good(mod, 4, 5), _good(mod, 5, 7)]
    anchors, rejected = mod.build_pure_anchors(cands)
    assert rejected == []
    assert [a.stratum for a in anchors] == ["2", "3-4", "3-4", "5+", "5+"]
    assert [mod.stratum_of(n) for n in (2, 3, 4, 5, 9)] == ["2", "3-4", "3-4", "5+", "5+"]
    assert len({a.item_id for a in anchors}) == 5


def _reasons(mod, cand):
    anchors, rejected = mod.build_pure_anchors([cand])
    assert anchors == []
    assert len(rejected) == 1
    return rejected[0][1]


def test_ac1_every_rejected_group_has_a_named_reason():
    mod = _load()
    quote = _quote("z")
    one = _cand(mod, 1, [_row(mod, 1, "A", T0, "a", quote)])
    assert _reasons(mod, one) == "too_few_articles"

    same_outlet = _cand(mod, 2, [_row(mod, 1, "A", T0, "a", quote), _row(mod, 2, "A", T0, "b", quote)])
    assert _reasons(mod, same_outlet) == "single_outlet"

    next_day = _cand(mod, 3, [_row(mod, 1, "A", datetime(2026, 11, 16, 23, 0, tzinfo=WIB), "a", quote),
                              _row(mod, 2, "B", datetime(2026, 11, 17, 1, 0, tzinfo=WIB), "b", quote)])
    assert _reasons(mod, next_day) == "multiple_days"

    # the same UTC day, two WIB days: the publication day is WIB's
    utc = timezone.utc
    wib_split = _cand(mod, 4, [_row(mod, 1, "A", datetime(2026, 11, 16, 15, 0, tzinfo=utc), "a", quote),
                               _row(mod, 2, "B", datetime(2026, 11, 16, 17, 30, tzinfo=utc), "b", quote)])
    assert _reasons(mod, wib_split) == "multiple_days"

    short = _good(mod, 5, 2, quote_tokens=11)
    assert _reasons(mod, short) == "no_shared_quote"

    # a quote shared by two members only is not shared by every member
    third = _row(mod, 906, "C", T0, "c6", _quote("other"))
    partial = _good(mod, 6, 2)
    assert _reasons(mod, _cand(mod, 6, partial.rows + [third])) == "no_shared_quote"

    copy_rows = [_row(mod, 1, "A", T0, "same", quote), _row(mod, 2, "B", T0 + timedelta(hours=1), "same", quote)]
    assert _reasons(mod, _cand(mod, 7, copy_rows)) == "near_copy"


def test_ac1_quote_is_compared_on_normalised_tokens():
    mod = _load()
    quote = _quote("n")
    a = _row(mod, 1, "A", T0, "a", quote)
    b = _row(mod, 2, "B", T0, "b", quote.upper().replace(" ", ",  "))
    anchors, rejected = mod.build_pure_anchors([_cand(mod, 1, [a, b])])
    assert len(anchors) == 1 and rejected == []


# ── AC2 ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def _anchor(mod, i, n_articles):
    return mod.PureAnchor(f"a{i}", "Entitas", [None] * n_articles, mod.stratum_of(n_articles))


def test_ac2_report_rates_with_wilson_upper_bounds_and_dissent_table():
    mod = _load()
    sizes = [2, 2, 2, 2, 3, 4, 5, 6, 2, 3]
    anchors = [_anchor(mod, i, n) for i, n in enumerate(sizes)]
    p, m, u = "pure", "mixed", "unsure"
    answers = {
        "a0": {"deepseek": p, "glm": p},
        "a1": {"deepseek": m, "glm": p},     # deepseek dissents
        "a2": {"deepseek": p, "glm": u},     # glm dissents
        "a3": {"deepseek": m, "glm": m},     # both fail: no split
        "a4": {"deepseek": p, "glm": p},
        "a5": {"deepseek": p, "glm": m},     # glm dissents
        "a6": {"deepseek": p, "glm": p},
        "a7": {"deepseek": u, "glm": p},     # deepseek dissents
        "a8": {"deepseek": p, "glm": p},
        "a9": {"deepseek": p, "glm": p},
    }
    r = mod.build_report(anchors, answers)

    assert r["n"] == 10
    assert r["per_judge"]["deepseek"] == {"k": 3, "n": 10, "rate": 0.3, "upper": jp.wilson_upper(3, 10)}
    assert r["per_judge"]["glm"] == {"k": 3, "n": 10, "rate": 0.3, "upper": jp.wilson_upper(3, 10)}
    assert r["strict_and"] == {"k": 5, "n": 10, "rate": 0.5, "upper": jp.wilson_upper(5, 10)}
    # stratum "2": a0 a1 a2 a3 a8 -> failing a1 a2 a3; "3-4": a4 a5 a9 -> a5; "5+": a6 a7 -> a7
    assert r["per_stratum"]["2"] == {"k": 3, "n": 5, "rate": 0.6, "upper": jp.wilson_upper(3, 5)}
    assert r["per_stratum"]["3-4"] == {"k": 1, "n": 3, "rate": 1 / 3, "upper": jp.wilson_upper(1, 3)}
    assert r["per_stratum"]["5+"] == {"k": 1, "n": 2, "rate": 0.5, "upper": jp.wilson_upper(1, 2)}

    splits = {row["item_id"]: row["dissenters"] for row in r["dissent"]}
    assert splits == {"a1": ["deepseek"], "a2": ["glm"], "a5": ["glm"], "a7": ["deepseek"]}
    assert r["dissent_counts"] == {"deepseek": 2, "glm": 2}
    assert r["both_fail"] == 1


def test_ac2_an_unparseable_answer_is_a_false_fail():
    mod = _load()
    anchors = [_anchor(mod, 0, 2)]
    r = mod.build_report(anchors, {"a0": {"deepseek": "pure", "glm": None}})
    assert r["strict_and"]["k"] == 1 and r["per_judge"]["glm"]["k"] == 1 and r["per_judge"]["deepseek"]["k"] == 0


# ── AC3 ─────────────────────────────────────────────────────────────────────────────────────────────────────────

class _Judge:
    priced = True

    def __init__(self, name, label="pure", in_tokens=1000, fail_on=None, priced=True):
        self.name, self.label, self.in_tokens, self.fail_on, self.priced = name, label, in_tokens, fail_on, priced
        self.calls = 0

    def complete(self, prompt):
        self.calls += 1
        if self.fail_on and self.fail_on in prompt:
            raise ProviderTransientError("down")
        return Completion(json.dumps({"label": self.label, "why": "ok"}), self.in_tokens, 20)


def _cands(mod, n):
    return [_good(mod, i, 2) for i in range(1, n + 1)]


def _run(mod, tmp_path, cands, judges, **kw):
    usage = []
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    report, code = mod.run_anchors(
        cands, judges, lambda *a: usage.append(a), "guide", str(out), str(out / "panel_anchor_cache.jsonl"), **kw)
    return report, code, usage, out


def test_ac3_read_only_db_eval_usage_and_frozen_files_untouched(tmp_path):
    mod = _load()
    db = t249._FakeDB()
    mod.load_candidates(db, [{"entity_id": 1, "name": "Entitas", "tier": "top", "mentions": 1}])
    assert db.queries and "SET TRANSACTION READ ONLY" in db.queries[0].upper()

    sentinels = {}
    out = tmp_path / "out"
    out.mkdir()
    for name in ("moment_cache.jsonl", "r5_search_dev.json", "r4_judge.json", "r8_frames_dev.json"):
        (out / name).write_text(f"FROZEN::{name}\n", encoding="utf-8")
        sentinels[name] = f"FROZEN::{name}\n"
    report, code, usage, out = _run(mod, tmp_path, _cands(mod, 205),
                                    [_Judge("glm-5.3-flash"), _Judge("fake-b", priced=False)])
    assert code == 0, report
    assert usage and all(u[0].startswith("eval:") for u in usage)
    for name, text in sentinels.items():
        assert (out / name).read_text(encoding="utf-8") == text
    written = json.loads((out / mod.REPORT_NAME).read_text(encoding="utf-8"))
    assert mod.REPORT_NAME == "panel_anchor_falsefail.json"
    assert written["n"] == 205 and written["strict_and"]["k"] == 0
    assert "moment_cache" not in open(SCRIPT, encoding="utf-8").read()

    with pytest.raises(ValueError):
        mod.eval_only_logger(lambda *a: None)("deepseek-v4-flash", 1, 1, 0.0)


def test_ac3_spend_stops_at_one_dollar_and_exits_1(tmp_path):
    mod = _load()
    # 530k input tokens at GLM's $0.015/M is ~$0.008 an item: 205 items would cost ~$1.6
    judges = [_Judge("glm-5.3-flash", in_tokens=530_000), _Judge("fake-b", priced=False)]
    report, code, usage, out = _run(mod, tmp_path, _cands(mod, 205), judges)
    spent = sum(u[3] for u in usage)
    assert 0.5 < spent <= 1.00, spent
    assert code == 1
    assert not (out / mod.REPORT_NAME).exists()


def test_ac3_fewer_than_200_anchors_exits_1_without_judging(tmp_path):
    mod = _load()
    judges = [_Judge("glm-5.3-flash"), _Judge("fake-b")]
    report, code, usage, out = _run(mod, tmp_path, _cands(mod, 199), judges)
    assert code == 1
    assert usage == [] and judges[0].calls == 0


def test_ac3_an_unjudged_anchor_exits_1(tmp_path):
    mod = _load()
    judges = [_Judge("glm-5.3-flash"), _Judge("fake-b", fail_on="Judul c7r0")]
    report, code, usage, out = _run(mod, tmp_path, _cands(mod, 205), judges)
    assert code == 1
    assert not (out / mod.REPORT_NAME).exists()

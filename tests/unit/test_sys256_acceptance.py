"""SYS-256 (#544): E3, the price of the floor timeline (central, evorg2, syndication-only rows)."""
import importlib.util
import json
import os
from datetime import datetime, timedelta, timezone

from newscrawler.core import judge_panel as jp
from newscrawler.core.extraction_provider import Completion, ProviderTransientError
from tests.unit import test_sys249_acceptance as t249

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "scripts", "experiments", "timeline_r9_floor.py")
WIB = timezone(timedelta(hours=7))
T0 = datetime(2026, 11, 16, 9, 0, tzinfo=WIB)


def _load():
    assert os.path.exists(SCRIPT), f"SYS-256: missing script {SCRIPT}"
    spec = importlib.util.spec_from_file_location("sys256_r9_floor", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _body(tag: str, n: int = 50) -> str:
    return " ".join(f"{tag}w{i}" for i in range(n))


def _row(mod, sid, source, hours, tag, body_tag=None):
    return mod.te.Row(sid, source, T0 + timedelta(hours=hours), f"Judul {tag}", _body(body_tag or tag),
                      f"Lead {tag}", {1: "Entitas"})


# ── AC1 ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_ac1_every_surviving_article_is_in_exactly_one_row_and_copies_group():
    mod = _load()
    rows = [
        _row(mod, 1, "KOMPAS", 0, "a"),
        _row(mod, 2, "DETIK", 1, "a2", body_tag="a"),           # a copy of 1, 1 h later
        _row(mod, 3, "DETIK", 2, "a3", body_tag="a"),           # a copy again, the same outlet as 2
        _row(mod, 4, "CNBC", 30, "a4", body_tag="a"),           # a copy but 29 h after the canonical: a row of its own
        _row(mod, 5, "TEMPO", 3, "b"),
        _row(mod, 6, "BISNIS", 4, "market"),                    # evorg2: market_movement
        _row(mod, 7, "BISNIS", 5, "c"),
    ]
    event_types = {1: "corporate_action", 2: None, 3: "other", 4: "legal_case", 5: "policy_announcement",
                   6: "market_movement", 7: "economic_data"}
    floor = mod.build_floor_rows(rows, event_types)

    seen = [m.sitemap_id for r in floor for m in r.members]
    assert sorted(seen) == [1, 2, 3, 4, 5], "every article that survives evorg2 is in exactly one row"
    multi = [r for r in floor if r.n_articles >= 2]
    assert len(multi) == 1
    group = multi[0]
    assert group.canonical.sitemap_id == 1, "the canonical article is the earliest"
    assert [m.sitemap_id for m in group.members] == [1, 2, 3]
    assert group.n_articles == 3 and group.n_outlets == 2
    singles = sorted(r.canonical.sitemap_id for r in floor if r.n_articles == 1)
    assert singles == [4, 5]
    assert all(r.n_outlets == 1 for r in floor if r.n_articles == 1)


def test_ac1_non_copies_stay_apart():
    mod = _load()
    rows = [_row(mod, 1, "A", 0, "x"), _row(mod, 2, "B", 1, "y")]
    floor = mod.build_floor_rows(rows, {})
    assert [r.n_articles for r in floor] == [1, 1]


# ── AC2 ─────────────────────────────────────────────────────────────────────────────────────────────────────────

class _Judge:
    def __init__(self, name, label="pure", in_tokens=1000, fail_on=None, priced=True):
        self.name, self.label, self.in_tokens, self.fail_on, self.priced = name, label, in_tokens, fail_on, priced
        self.calls = 0

    def complete(self, prompt):
        self.calls += 1
        if self.fail_on and self.fail_on in prompt:
            raise ProviderTransientError("down")
        return Completion(json.dumps({"label": self.label, "why": "ok"}), self.in_tokens, 20)


def _dataset(mod, n_entities, tiers=("top", "mid", "tail")):
    """Each entity: one 2-outlet copy pair and one single article."""
    rows_by_entity = {}
    for e in range(1, n_entities + 1):
        entity = {"entity_id": e, "name": f"Entitas {e}", "tier": tiers[e % len(tiers)], "mentions": 1000}
        rows = [_row(mod, e * 10 + 1, "KOMPAS", 0, f"e{e}a"),
                _row(mod, e * 10 + 2, "DETIK", 1, f"e{e}a2", body_tag=f"e{e}a"),
                _row(mod, e * 10 + 3, "TEMPO", 5, f"e{e}b")]
        rows_by_entity[e] = (entity, rows)
    return rows_by_entity


def _run(mod, tmp_path, rows_by_entity, judges, **kw):
    usage = []
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    report, code = mod.run_floor(rows_by_entity, {}, judges, lambda *a: usage.append(a), "guide", str(out),
                                 str(out / "r9_floor_cache.jsonl"), **kw)
    return report, code, usage, out


def test_ac2_read_only_db_eval_usage_and_frozen_files_untouched(tmp_path):
    mod = _load()
    db = t249._FakeDB()
    mod.load_floor_dataset(db, [{"entity_id": 1, "name": "Entitas", "tier": "top", "mentions": 1}])
    assert db.queries and "SET TRANSACTION READ ONLY" in db.queries[0].upper()

    out = tmp_path / "out"
    out.mkdir()
    frozen = {}
    for name in ("r4_judge_cache.jsonl", "r5_gates_dev.json", "r5_search_dev.json", "r6_search_dev.json",
                 "r7_search_dev.json", "r8_frames_dev.json", "r8_frames_cache.jsonl", "moment_cache.jsonl"):
        (out / name).write_text(f"FROZEN::{name}\n", encoding="utf-8")
        frozen[name] = f"FROZEN::{name}\n"
    report, code, usage, out = _run(mod, tmp_path, _dataset(mod, 30),
                                    [_Judge("glm-5.3-flash"), _Judge("fake-b", priced=False)])
    assert code == 0, report
    assert usage and all(u[0].startswith("eval:") for u in usage)
    for name, text in frozen.items():
        assert (out / name).read_text(encoding="utf-8") == text
    assert (out / mod.REPORT_NAME).exists() and mod.REPORT_NAME == "r9_floor_dev.json"
    assert "moment_cache" not in open(SCRIPT, encoding="utf-8").read()


def test_ac2_spend_stops_at_a_quarter_dollar_and_exits_1(tmp_path):
    mod = _load()
    # 530k input tokens at GLM's $0.015/M is ~$0.008 an item; 60 multi-article rows would cost ~$0.48
    judges = [_Judge("glm-5.3-flash", in_tokens=530_000), _Judge("fake-b", priced=False)]
    report, code, usage, out = _run(mod, tmp_path, _dataset(mod, 60), judges)
    spent = sum(u[3] for u in usage)
    assert 0.10 < spent <= 0.25, spent
    assert code == 1
    assert report["incomplete"], "rows the cap left unjudged are listed"


def test_ac2_an_unjudged_row_is_listed_in_incomplete_and_exits_1(tmp_path):
    mod = _load()
    judges = [_Judge("glm-5.3-flash"), _Judge("fake-b", fail_on="Judul e7a")]
    report, code, usage, out = _run(mod, tmp_path, _dataset(mod, 30), judges)
    assert code == 1
    assert len(report["incomplete"]) == 1 and "|7|" in report["incomplete"][0]
    assert report["status"] == "INCOMPLETE"


# ── AC3 (the printed numbers and the verdict) ───────────────────────────────────────────────────────────────────

def test_ac3_report_numbers_and_pass_fail_underpowered(tmp_path):
    mod = _load()
    report, code, _, out = _run(mod, tmp_path, _dataset(mod, 60), [_Judge("glm-5.3-flash"), _Judge("fake-b")])
    assert code == 0
    assert report["status"] == "PASS"
    assert report["purity"]["n"] == 60 and report["purity"]["pure"] == 60
    assert report["purity"]["lower"] == 1.0 - jp.wilson_upper(0, 60)
    assert report["central_articles"] == 180 and report["articles_in_multi_rows"] == 120
    assert report["share_central"] == 120 / 180
    assert set(report["rows_per_entity_month"]) == {"top", "mid", "tail"}
    top = report["rows_per_entity_month"]["top"]
    n_top = sum(1 for e, _ in _dataset(mod, 60).values() if e["tier"] == "top")
    months = mod.te.WINDOW_DAYS / 30
    assert top["all"] == 2 * n_top / (n_top * months) and top["multi"] == n_top / (n_top * months)
    assert json.loads((out / mod.REPORT_NAME).read_text(encoding="utf-8"))["status"] == "PASS"

    (tmp_path / "m").mkdir()
    mixed, code, _, _ = _run(mod, tmp_path / "m", _dataset(mod, 60),
                             [_Judge("glm-5.3-flash", label="mixed"), _Judge("fake-b", label="mixed")])
    assert code == 0 and mixed["status"] == "FAIL"

    (tmp_path / "u").mkdir()
    under, code, _, _ = _run(mod, tmp_path / "u", _dataset(mod, 57), [_Judge("glm-5.3-flash"), _Judge("fake-b")])
    assert code == 0 and under["status"] == "UNDERPOWERED"


def test_ac3_at_most_100_rows_are_judged_by_seed(tmp_path):
    mod = _load()
    judges = [_Judge("glm-5.3-flash"), _Judge("fake-b")]
    report, code, _, _ = _run(mod, tmp_path, _dataset(mod, 130), judges)
    assert code == 0 and report["purity"]["n"] == 100 and report["multi_rows"] == 130
    assert mod.SEED == 20261124 and mod.MAX_ROWS == 100 and mod.MIN_ROWS == 58 and mod.MAX_USD == 0.25

"""SYS-255 (#542): acceptance tests for the E1 kill test: per-article event frames (parse + refusal), the frame
conflict rule, and the dev run's safety (read-only DB, eval-only usage, SYS-241/249/252/254 artifacts untouched,
<= $1.00, an article without a frame is incomplete) and its KEEP/KILL decision."""
import importlib.util
import json
import os
import sys
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from newscrawler.core import event_card as ec, event_moments as em, judge_panel as jp

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EXP_DIR = os.path.join(ROOT, "scripts", "experiments")
SCRIPT = os.path.join(EXP_DIR, "timeline_r8_frames.py")
T0 = datetime(2026, 11, 16, 8, 0, tzinfo=timezone(timedelta(hours=7)))
TARGET = 1

FROZEN_FILES = (
    # SYS-241
    "r4_judge.json", "r4_judge_cache.jsonl", "r5_gates_dev.json", "r5_gates_judge_cache.jsonl",
    "r5_labels_cache.jsonl",
    # SYS-249
    "r5_search_dev.json", "r5_search_judge_cache.jsonl", "r5_search_labels_cache.jsonl",
    # SYS-252
    "r6_search_dev.json", "r6_search_judge_cache.jsonl", "r6_search_labels_cache.jsonl",
    # SYS-254
    "r7_search_dev.json", "r7_search_judge_cache.jsonl", "r7_search_labels_cache.jsonl",
)


def _load():
    assert os.path.exists(SCRIPT), f"SYS-255: missing script {SCRIPT}"
    spec = importlib.util.spec_from_file_location("sys255_r8_frames", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _reply(**over):
    base = {"actor": "Bank Central Asia", "action": "announce", "event_date": "2026-11-17", "date_kind": "occurred",
            "key_numbers": [[300, "rupiah", "dividen per saham"]], "is_roundup": False}
    base.update(over)
    return json.dumps({k: v for k, v in base.items() if v != "__drop__"})


def _refusal_reason(mod, reply, published_at=T0) -> str:
    with pytest.raises(mod.FrameRefused) as exc:
        mod.parse_frame(reply, published_at)
    return str(exc.value.reason)


# ── AC1: parse_frame ─────────────────────────────────────────────────────────────────────────────

def test_ac1_parse_frame_returns_the_six_slots():
    mod = _load()
    f = mod.parse_frame(_reply(), T0)
    assert f.actor == "Bank Central Asia"
    assert f.action == "announce" and f.action in mod.ACTIONS
    assert f.event_date == "2026-11-17"
    assert f.date_kind == "occurred" and f.date_kind in mod.DATE_KINDS
    assert f.key_numbers == [[300, "rupiah", "dividen per saham"]]
    assert f.is_roundup is False
    assert set(mod.DATE_KINDS) == {"occurred", "scheduled", "deadline", "target"}


def test_ac1_relative_date_is_resolved_against_the_publication_time():
    mod = _load()
    # published 2026-11-16 08:00 WIB: "besok" is 2026-11-17, "kemarin" 2026-11-15
    assert mod.parse_frame(_reply(event_date="besok", date_kind="scheduled"), T0).event_date == "2026-11-17"
    assert mod.parse_frame(_reply(event_date="kemarin"), T0).event_date == "2026-11-15"
    assert mod.parse_frame(_reply(event_date="hari ini"), T0).event_date == "2026-11-16"


def test_ac1_absent_values_are_slots_not_refusals():
    mod = _load()
    f = mod.parse_frame(_reply(actor=None, event_date=None, date_kind=None, key_numbers=[]), T0)
    assert f.actor is None and f.event_date is None and f.date_kind is None and f.key_numbers == []


@pytest.mark.parametrize("field", ["actor", "action", "event_date", "date_kind", "key_numbers", "is_roundup"])
def test_ac1_missing_field_is_refused_with_its_name(field):
    mod = _load()
    reason = _refusal_reason(mod, _reply(**{field: "__drop__"}))
    assert field in reason, f"SYS-255 AC1: refusal for a missing {field} does not name it: {reason!r}"


def test_ac1_refusals_name_their_reason_and_never_default():
    mod = _load()
    assert "date" in _refusal_reason(mod, _reply(event_date="17 November"))
    assert "date" in _refusal_reason(mod, _reply(event_date="2026-13-45"))
    assert "action" in _refusal_reason(mod, _reply(action="celebrate"))
    assert "date_kind" in _refusal_reason(mod, _reply(date_kind="happened"))
    assert "date_kind" in _refusal_reason(mod, _reply(date_kind=None))          # a date needs its kind
    assert "key_numbers" in _refusal_reason(mod, _reply(key_numbers=[[300, "rupiah"]]))
    assert "key_numbers" in _refusal_reason(mod, _reply(key_numbers=[["tiga ratus", "rupiah", "dividen"]]))
    assert "is_roundup" in _refusal_reason(mod, _reply(is_roundup="ya"))
    assert _refusal_reason(mod, "not json at all")
    assert _refusal_reason(mod, "")


def test_ac1_prompt_carries_the_publication_date_the_text_and_the_closed_action_list():
    mod = _load()
    row = SimpleNamespace(sitemap_id=7, source="KOMPAS", published_at=T0, title="BCA umumkan dividen",
                          body="BCA umumkan dividen Rp 300 per saham besok.\n\nParagraf kedua.",
                          lead="BCA umumkan dividen Rp 300 per saham besok.", entities={TARGET: "Bank Central Asia"})
    prompt = mod.frame_prompt(row, "Bank Central Asia")
    assert "2026-11-16" in prompt and "BCA umumkan dividen" in prompt and "Paragraf kedua" in prompt
    assert all(a in prompt for a in mod.ACTIONS), "SYS-255 AC1: the closed action list is not in the prompt"
    assert all(k in prompt for k in mod.DATE_KINDS)


# ── AC2: frame_conflict ──────────────────────────────────────────────────────────────────────────

def _f(mod, **over):
    base = dict(actor="Bank Central Asia", action="announce", event_date="2026-11-17", date_kind="occurred",
                key_numbers=[[300, "rupiah", "dividen per saham"]], is_roundup=False)
    base.update(over)
    return mod.Frame(**base)


def test_ac2_same_frame_never_conflicts():
    mod = _load()
    assert mod.frame_conflict(_f(mod), _f(mod)) is None


def test_ac2_conflicting_event_date_needs_the_same_date_kind():
    mod = _load()
    assert mod.frame_conflict(_f(mod), _f(mod, event_date="2026-11-27")) == "conflicting_event_date"
    # an occurred date and a scheduled date are different slots: "opened 17 Nov" vs "opens 27 Nov" is not this test
    assert mod.frame_conflict(_f(mod), _f(mod, event_date="2026-11-27", date_kind="scheduled")) is None


def test_ac2_conflicting_number_needs_the_same_measure_and_unit_and_no_common_value():
    mod = _load()
    a = _f(mod)
    assert mod.frame_conflict(a, _f(mod, key_numbers=[[500, "rupiah", "dividen per saham"]])) == "conflicting_number"
    assert mod.frame_conflict(a, _f(mod, key_numbers=[[300, "rupiah", "dividen per saham"],
                                                      [500, "rupiah", "dividen per saham"]])) is None   # a common value
    assert mod.frame_conflict(a, _f(mod, key_numbers=[[500, "persen", "dividen per saham"]])) is None     # other unit
    assert mod.frame_conflict(a, _f(mod, key_numbers=[[500, "rupiah", "laba bersih"]])) is None           # other measure
    assert mod.frame_conflict(a, _f(mod, key_numbers=[[500.0, "Rupiah", " Dividen per saham "]])) == "conflicting_number"
    assert mod.frame_conflict(a, _f(mod, key_numbers=[[300.0, "rupiah", "dividen per saham"]])) is None


def test_ac2_different_actor_is_two_offices_not_a_less_specific_name():
    mod = _load()
    a = _f(mod, actor="Partai Gerindra Sulawesi Barat")
    assert mod.frame_conflict(a, _f(mod, actor="Partai Gerindra Sulawesi Tenggara")) == "different_actor"
    assert mod.frame_conflict(_f(mod, actor="Prabowo Subianto"), _f(mod, actor="Gibran Rakabuming")) == "different_actor"
    assert mod.frame_conflict(a, _f(mod, actor="Partai Gerindra")) is None       # the same actor, less specific
    assert mod.frame_conflict(_f(mod, actor="Partai Gerindra"), a) is None


def test_ac2_different_action():
    mod = _load()
    assert mod.frame_conflict(_f(mod), _f(mod, action="arrest")) == "different_action"
    assert "other" in mod.ACTIONS
    assert mod.frame_conflict(_f(mod), _f(mod, action="other")) is None          # "other" says nothing


def test_ac2_a_missing_slot_on_either_side_is_never_a_conflict():
    mod = _load()
    empty = _f(mod, actor=None, event_date=None, date_kind=None, key_numbers=[])
    other = _f(mod, actor="Gibran Rakabuming", event_date="2026-11-27", key_numbers=[[1, "unit", "x"]])
    assert mod.frame_conflict(empty, other) is None and mod.frame_conflict(other, empty) is None
    assert mod.frame_conflict(_f(mod, event_date=None, date_kind=None), _f(mod, event_date="2026-11-27")) is None


def test_ac2_a_roundup_has_no_single_event_to_conflict_with():
    mod = _load()
    roundup = _f(mod, actor="Bank Central Asia", action="state", event_date="2026-11-27", is_roundup=True)
    assert mod.frame_conflict(_f(mod), roundup) is None and mod.frame_conflict(roundup, _f(mod)) is None


def test_ac2_a_moment_is_frame_split_when_any_two_members_conflict():
    mod = _load()
    ok = [_f(mod), _f(mod), _f(mod, event_date=None, date_kind=None)]
    assert mod.frame_split(ok) is None
    assert mod.frame_split([]) is None and mod.frame_split([_f(mod)]) is None
    split = ok + [_f(mod, event_date="2026-11-27")]
    assert mod.frame_split(split) == "conflicting_event_date"
    # the first and last conflict although every neighbour pair agrees
    chain = [_f(mod, key_numbers=[[300, "rupiah", "dividen per saham"]]),
             _f(mod, key_numbers=[[300, "rupiah", "dividen per saham"], [500, "rupiah", "dividen per saham"]]),
             _f(mod, key_numbers=[[500, "rupiah", "dividen per saham"]])]
    assert mod.frame_split(chain) == "conflicting_number"


# ── AC3: the run's safety ────────────────────────────────────────────────────────────────────────

def _row(sitemap_id: int, hours: float, source: str, headline: str, lead: str):
    return SimpleNamespace(sitemap_id=sitemap_id, source=source, published_at=T0 + timedelta(hours=hours),
                           title=headline, body=lead + "\n\nParagraf tambahan tentang Bank Central Asia.",
                           lead=lead, entities={TARGET: "Bank Central Asia"})


def _deg(d: float):
    import math
    return [math.cos(math.radians(d)), math.sin(math.radians(d)), 0.0]


def _inputs(tmp_path):
    entities = [{"entity_id": TARGET, "name": "Bank Central Asia", "tier": "top", "mentions": 1500}]
    rows = [
        _row(1, 0.0, "KOMPAS", "Bank Central Asia umumkan dividen Rp 300 per saham",
             "Bank Central Asia menyetujui dividen Rp 300 per saham pada RUPS Jakarta."),
        _row(2, 6.0, "DETIK", "RUPS Bank Central Asia tetapkan dividen Rp 300",
             "Rapat umum pemegang saham Bank Central Asia menetapkan dividen Rp 300 per saham."),
        _row(3, 12.0, "BISNIS", "IHSG dan Bank Central Asia menguat tipis",
             "Saham Bank Central Asia menguat pada penutupan perdagangan bursa hari ini."),
        _row(4, 96.0, "TEMPO", "Bank Central Asia luncurkan layanan kredit digital baru",
             "Bank Central Asia meluncurkan layanan kredit digital di Jakarta untuk nasabah ritel."),
        _row(5, 100.0, "CNBC", "Layanan kredit digital Bank Central Asia resmi meluncur",
             "Bank Central Asia resmi meluncurkan layanan kredit digital untuk segmen ritel."),
    ]
    rows_by_entity = {TARGET: (entities[0], rows)}
    rows_by_id = {r.sitemap_id: r for r in rows}
    event_types = {1: "corporate_action", 2: "corporate_action", 3: "market_movement",
                   4: "corporate_action", 5: "corporate_action"}
    # 23 degrees apart = cosine distance 0.0795: above the 0.07 atom cut, within the 0.095 proposal ceiling;
    # the winner arm forms two moments from these: {1, 2} and {4, 5} (row 3 stays alone)
    vecs = {1: _deg(0.0), 2: _deg(23.0), 3: _deg(46.0), 4: _deg(90.0), 5: _deg(113.0)}
    sentinels = {}
    for fname in FROZEN_FILES:
        content = f"FROZEN_SENTINEL::{fname}\n"
        (tmp_path / fname).write_text(content, encoding="utf-8")
        sentinels[fname] = content
    return rows_by_entity, rows_by_id, event_types, vecs, sentinels


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows

    def __iter__(self):
        return iter(self._rows)


class _FakeDB:
    def __init__(self):
        self.sessions = []

    @contextmanager
    def get_session(self):
        queries = []
        self.sessions.append(queries)

        class _S:
            def execute(self, stmt, params=None):
                queries.append(str(stmt))
                return _FakeResult([])

        yield _S()


class _FakePanel:
    """`mixed` for a moment that has a member headline containing RUPS, `pure` otherwise."""

    def __init__(self, tracker, usage_log, cost=0.0):
        self.judges = [SimpleNamespace(name="fake-moment")]
        self.cache = {}
        self.spent = 0.0
        self._tracker, self._log, self._cost = tracker, usage_log, cost

    def judge(self, item, key=""):
        if self._cost:
            assert self._tracker.try_reserve(self._cost)
            self._tracker.settle(self._cost, self._cost)
            self.spent += self._cost
            self._log.append(("eval:fake-moment", 100, 20, self._cost))
        mixed = any("RUPS" in m["headline"] for m in item["members"])
        return jp.Verdict("mixed", "fake splice") if mixed else jp.Verdict("pure", "fake ok")


def _pair_factory(log_model_key="eval:deepseek-v4-flash", cost=0.0):
    def make_pair_judge(tracker, log_fn):
        served = {"usd": 0.0}

        def _j(card_a, card_b):
            if cost:
                if not tracker.try_reserve(cost):
                    raise em.BudgetSpent("cap reached")
                tracker.settle(cost, cost)
                log_fn(log_model_key, 200, 20, cost)
            return "same"
        return _j, (lambda: 0.0), (lambda: served["usd"])
    return make_pair_judge


def _frame_fn(mod, frames, usage_log=None, cost=0.0, key="eval:deepseek-v4-flash", missing=(), attempts=None):
    """frame_fn(tracker, row, log_usage) -> (Frame | None, refusal reason | None, attempts)."""
    attempts = attempts or {}

    def frame_fn(tracker, row, log_usage):
        sid = row.sitemap_id
        if cost:
            if not tracker.try_reserve(cost):
                return None, "budget_spent", 0
            tracker.settle(cost, cost)
            log_usage(key, 300, 60, cost)
        if sid in missing:
            return None, "action: 'celebrate' is not on the closed list", attempts.get(sid, 3)
        return frames[sid], None, attempts.get(sid, 1)
    return frame_fn


def _frames(mod, split_moment_one=True):
    kw = dict(key_numbers=[], is_roundup=False)
    return {
        1: mod.Frame(actor="Bank Central Asia", action="announce", event_date="2026-11-17", date_kind="occurred", **kw),
        2: mod.Frame(actor="Bank Central Asia", action="announce",
                     event_date="2026-11-27" if split_moment_one else "2026-11-17", date_kind="occurred", **kw),
        3: mod.Frame(actor=None, action="other", event_date=None, date_kind=None, **kw),
        4: mod.Frame(actor="Bank Central Asia", action="launch", event_date="2026-11-20", date_kind="occurred", **kw),
        5: mod.Frame(actor="Bank Central Asia", action="launch", event_date="2026-11-20", date_kind="occurred", **kw),
    }


def _run(mod, tmp_path, inputs, frame_fn, usage_log, panel_cost=0.0, max_usd=1.00, pair_factory=None,
         reference_report=None, purity_sample=100):
    rows_by_entity, rows_by_id, event_types, vecs = inputs[:4]

    def log_usage(api, inp, out, usd):
        usage_log.append((api, inp, out, usd))

    def make_panels(tracker, log_fn):
        return (_FakePanel(tracker, usage_log, panel_cost), _FakePanel(tracker, usage_log, panel_cost))

    return mod.run_frames(rows_by_entity, rows_by_id, event_types, vecs, out_dir=str(tmp_path),
                          make_pair_judge=pair_factory or _pair_factory(), make_panels=make_panels,
                          frame_fn=frame_fn, log_usage=log_usage, reference_report=reference_report,
                          max_usd=max_usd, purity_sample=purity_sample)


def test_ac3_max_usd_is_one_dollar():
    assert _load().MAX_USD <= 1.00


def test_ac3_every_db_read_is_read_only():
    mod = _load()
    db = _FakeDB()
    mod.load_dev_dataset(db, [{"entity_id": TARGET, "name": "BCA", "tier": "top", "mentions": 1500}], {1: [1.0]})
    assert db.sessions, "SYS-255 AC3: the dataset read opened no session"
    for queries in db.sessions:
        assert queries and "SET TRANSACTION READ ONLY" in queries[0].upper(), \
            f"SYS-255 AC3: a session read without SET TRANSACTION READ ONLY first: {queries[:1]}"


def test_ac3_frozen_files_untouched_and_report_written(tmp_path):
    mod = _load()
    inputs = _inputs(tmp_path)
    usage_log = []
    report = _run(mod, tmp_path, inputs, _frame_fn(mod, _frames(mod), usage_log, cost=0.001), usage_log)
    for fname, content in inputs[4].items():
        assert (tmp_path / fname).read_text(encoding="utf-8") == content, f"SYS-255 AC3: wrote frozen {fname}"
    out = tmp_path / "r8_frames_dev.json"
    assert out.exists(), "SYS-255 AC3: r8_frames_dev.json not written"
    assert json.loads(out.read_text(encoding="utf-8"))["decision"] == report["decision"]
    assert report["incomplete"] == [] and mod.exit_status(report) == 0
    assert usage_log and all(api.startswith("eval:") for api, *_ in usage_log), usage_log


def test_ac3_a_non_eval_usage_key_never_reaches_the_log(tmp_path):
    mod = _load()
    usage_log = []
    seen = []

    def log_usage(api, inp, out, usd):
        seen.append(api)

    rows_by_entity, rows_by_id, event_types, vecs, _ = _inputs(tmp_path)

    def frame_fn(tracker, row, log):
        log("web:deepseek-v4-flash", 10, 10, 0.0)
        return _frames(mod)[row.sitemap_id], None, 1

    with pytest.raises(ValueError):
        mod.run_frames(rows_by_entity, rows_by_id, event_types, vecs, out_dir=str(tmp_path),
                       make_pair_judge=_pair_factory(), make_panels=lambda t, l: (_FakePanel(t, []), _FakePanel(t, [])),
                       frame_fn=frame_fn, log_usage=log_usage, reference_report=None, max_usd=1.00, purity_sample=100)
    assert not [s for s in seen if not s.startswith("eval:")], seen


def test_ac3_spend_stops_at_one_dollar_and_the_unframed_articles_are_incomplete(tmp_path):
    mod = _load()
    usage_log = []
    report = _run(mod, tmp_path, _inputs(tmp_path), _frame_fn(mod, _frames(mod), usage_log, cost=0.60), usage_log,
                  panel_cost=0.0)
    assert sum(u[3] for u in usage_log) <= 1.00
    assert report["spend_usd"]["total"] <= 1.00
    assert report["incomplete"] and mod.exit_status(report) == 1
    assert report["decision"] not in ("KEEP", "KILL")


def test_ac3_an_article_without_a_parsed_frame_is_listed_and_the_run_exits_1(tmp_path):
    mod = _load()
    usage_log = []
    report = _run(mod, tmp_path, _inputs(tmp_path), _frame_fn(mod, _frames(mod), usage_log, missing={2}), usage_log)
    assert report["incomplete"], "SYS-255 AC3: an article with no parsed frame left incomplete == []"
    assert any("2" in str(stage) for stage in report["incomplete"])
    assert 2 in [int(s) for s in report["frames_unparsed"]]
    assert mod.exit_status(report) == 1
    assert report["decision"] not in ("KEEP", "KILL"), "SYS-255 AC3: a partly framed sample was decided"


def test_ac3_a_clean_run_exits_0(tmp_path):
    mod = _load()
    report = _run(mod, tmp_path, _inputs(tmp_path), _frame_fn(mod, _frames(mod), None), [])
    assert report["incomplete"] == [] and mod.exit_status(report) == 0


# ── AC4: the count, the decision, the sample ─────────────────────────────────────────────────────

def test_ac4_counts_split_by_reason_among_the_mixed_and_the_pure(tmp_path):
    mod = _load()
    report = _run(mod, tmp_path, _inputs(tmp_path), _frame_fn(mod, _frames(mod), None), [])
    assert report["sample_n"] == 2
    assert report["mixed_n"] == 1 and report["pure_n"] == 1          # {1, 2} is mixed (RUPS), {4, 5} pure
    assert report["mixed_split"] == 1 and report["mixed_split_by_reason"] == {"conflicting_event_date": 1}
    assert report["pure_split"] == 0 and report["pure_split_by_reason"] == {}


def test_ac4_a_pure_moment_split_by_frames_is_counted_as_a_false_split(tmp_path):
    mod = _load()
    frames = _frames(mod, split_moment_one=False)
    frames[5] = frames[5]._replace(event_date="2026-11-21")           # {4, 5}: the pure one
    report = _run(mod, tmp_path, _inputs(tmp_path), _frame_fn(mod, frames, None), [])
    assert report["mixed_split"] == 0
    assert report["pure_split"] == 1 and report["pure_split_by_reason"] == {"conflicting_event_date": 1}


def test_ac4_the_frame_refusal_rate_and_spend_are_reported(tmp_path):
    mod = _load()
    usage_log = []
    fn = _frame_fn(mod, _frames(mod), usage_log, cost=0.001, attempts={2: 2})   # 5 attempts for 4 articles, 1 refused
    report = _run(mod, tmp_path, _inputs(tmp_path), fn, usage_log)
    assert report["frames_total"] == 4 and report["frames_unparsed"] == {}
    assert report["frame_refusal_rate"] == pytest.approx(1 / 5)
    assert report["spend_usd"]["total"] == pytest.approx(0.004)


@pytest.mark.parametrize("mixed_split,mixed_n,pure_split,pure_n,expected", [
    (9, 13, 15, 87, "KEEP"),
    (13, 13, 0, 87, "KEEP"),
    (8, 13, 0, 87, "KILL"),
    (9, 13, 16, 87, "KILL"),
    (0, 13, 0, 87, "KILL"),
])
def test_ac4_keep_needs_9_of_13_mixed_and_at_most_15_of_87_pure(mixed_split, mixed_n, pure_split, pure_n, expected):
    assert _load().decide(mixed_split, mixed_n, pure_split, pure_n) == expected


def test_ac4_the_decision_is_printed(tmp_path, capsys):
    mod = _load()
    report = _run(mod, tmp_path, _inputs(tmp_path), _frame_fn(mod, _frames(mod), None), [])
    out = capsys.readouterr().out
    assert report["decision"] in ("KEEP", "KILL") and report["decision"] in out
    assert "refusal" in out.lower() and "spend" in out.lower()


def test_ac4_a_sample_that_is_not_sys254s_is_incomplete(tmp_path):
    mod = _load()
    key = mod.r5s._moment_key("r5s_pur", TARGET, [1, 2])
    good = {"gates": {"purity": {"n": 2}}, "failure_breakdown": {"purity": {"cases": [{"key": key}]}}}
    report = _run(mod, tmp_path, _inputs(tmp_path), _frame_fn(mod, _frames(mod), None), [], reference_report=good)
    assert report["incomplete"] == [] and report["decision"] in ("KEEP", "KILL")

    bad = {"gates": {"purity": {"n": 2}}, "failure_breakdown": {"purity": {"cases": [{"key": "r5s_pur|1|deadbeef"}]}}}
    report = _run(mod, tmp_path, _inputs(tmp_path), _frame_fn(mod, _frames(mod), None), [], reference_report=bad)
    assert report["incomplete"] and mod.exit_status(report) == 1


def test_ac4_the_replay_judge_reads_the_cache_and_never_pays(tmp_path):
    mod = _load()
    atom_a = ec.Atom("1:1", [ec.Article(1, T0, "Bank Central Asia umumkan dividen", "Lead A.", {TARGET: "BCA"})], [1.0, 0.0])
    atom_b = ec.Atom("1:2", [ec.Article(2, T0, "RUPS Bank Central Asia tetapkan", "Lead B.", {TARGET: "BCA"})], [1.0, 0.0])
    card_a, card_b = ec.build_card([atom_a]), ec.build_card([atom_b])
    cache = {mod.pair_key(card_a, card_b): {"verdict": "same", "cost_usd": 0.0001}}
    factory = mod.make_cached_pair_judge(cache)
    judge, spent, served = factory(None, lambda *a: None)
    assert judge(card_a, card_b) == "same" and spent() == 0.0
    with pytest.raises(em.BudgetSpent):
        judge(card_b, card_a)                                         # not cached: refuse, never call a model

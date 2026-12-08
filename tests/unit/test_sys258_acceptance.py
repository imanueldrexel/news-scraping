"""SYS-258 (#546): acceptance tests for E1b, the frame rule v2 on a fresh dev draw: `parse_frame_v2` (entity-id
actors, refusals), `frame_conflict_v2` (date tolerance and window, actor ids and branches, action classes), the two
moment rules (any pair, consensus), and the dev B run's safety (read-only DB, eval-only usage, SYS-241/249/252/254/255
artifacts untouched, <= $1.50, an article without a frame is incomplete, an overlapping draw exits 2) and its per-arm
KEEP/KILL decision."""
import importlib.util
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from newscrawler.core import judge_panel as jp
from tests.unit.test_sys255_acceptance import (  # noqa: F401
    EXP_DIR, FROZEN_FILES, T0, TARGET, _FakeDB, _FakePanel, _inputs as _inputs255, _pair_factory, _row,
)

SCRIPT = os.path.join(EXP_DIR, "timeline_r10_frames_v2.py")
CANDIDATES = [33, 44, 55]
PUB = date(2026, 11, 16)
# SYS-255's report/cache (r8) and SYS-256's (r9), and the shared vector cache, are frozen too
EXTRA_FROZEN = ("r8_frames_dev.json", "r8_frames_cache.jsonl", "r9_floor_dev.json", "r9_floor_cache.jsonl",
                "vec_e5_large.npz", "dev_entities.json")
REPORT = "r10_frames_v2_dev_b.json"


def _load():
    assert os.path.exists(SCRIPT), f"SYS-258: missing script {SCRIPT}"
    if EXP_DIR not in sys.path:
        sys.path.insert(0, EXP_DIR)
    spec = importlib.util.spec_from_file_location("sys258_r10_frames_v2", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _reply(**over):
    base = {"actor_id": 33, "actor_branch": "Sulawesi Barat", "action": "announce", "event_date": "2026-11-17",
            "date_kind": "occurred", "key_numbers": [[300, "rupiah", "dividen per saham"]], "is_roundup": False}
    base.update(over)
    return json.dumps({k: v for k, v in base.items() if v != "__drop__"})


def _refusal_reason(mod, reply, candidates=CANDIDATES, published_at=T0) -> str:
    with pytest.raises(mod.FrameRefused) as exc:
        mod.parse_frame_v2(reply, published_at, candidates)
    return str(exc.value.reason)


# ── AC1: parse_frame_v2 ──────────────────────────────────────────────────────────────────────────

def test_ac1_parse_frame_v2_returns_the_seven_slots():
    mod = _load()
    f = mod.parse_frame_v2(_reply(), T0, CANDIDATES)
    assert f.actor_id == 33 and f.actor_branch == "Sulawesi Barat"
    assert f.action == "announce"
    assert f.event_date == "2026-11-17" and f.date_kind == "occurred"
    assert f.key_numbers == [[300, "rupiah", "dividen per saham"]]
    assert f.is_roundup is False
    assert set(mod.FrameV2._fields) == {"actor_id", "actor_branch", "action", "event_date", "date_kind",
                                        "key_numbers", "is_roundup"}


def test_ac1_the_action_list_is_sys255s():
    mod = _load()
    import timeline_r8_frames as r8
    assert tuple(mod.ACTIONS) == tuple(r8.ACTIONS) and len(mod.ACTIONS) == 15
    assert tuple(mod.DATE_KINDS) == tuple(r8.DATE_KINDS)


def test_ac1_absent_values_are_slots_not_refusals():
    mod = _load()
    f = mod.parse_frame_v2(_reply(actor_id=None, actor_branch=None, event_date=None, date_kind=None,
                                  key_numbers=[]), T0, CANDIDATES)
    assert f.actor_id is None and f.actor_branch is None and f.event_date is None and f.date_kind is None


def test_ac1_an_actor_id_outside_the_candidate_list_is_refused_and_never_defaulted():
    mod = _load()
    reason = _refusal_reason(mod, _reply(actor_id=99))
    assert "actor_id" in reason and "99" in reason
    assert "actor_id" in _refusal_reason(mod, _reply(actor_id="33"))      # a string is not an id of the list
    assert "actor_id" in _refusal_reason(mod, _reply(actor_id=True))
    assert "actor_id" in _refusal_reason(mod, _reply(actor_id=33), candidates=[])      # no candidate: only null
    assert mod.parse_frame_v2(_reply(actor_id=None), T0, []).actor_id is None


@pytest.mark.parametrize("field", ["actor_id", "actor_branch", "action", "event_date", "date_kind", "key_numbers",
                                   "is_roundup"])
def test_ac1_missing_field_is_refused_with_its_name(field):
    mod = _load()
    reason = _refusal_reason(mod, _reply(**{field: "__drop__"}))
    assert field in reason, f"SYS-258 AC1: refusal for a missing {field} does not name it: {reason!r}"


def test_ac1_a_non_iso_date_an_unlisted_action_and_other_bad_slots_are_refused_with_a_reason():
    mod = _load()
    assert "date" in _refusal_reason(mod, _reply(event_date="17 November"))
    assert "date" in _refusal_reason(mod, _reply(event_date="2026-13-45"))
    assert "action" in _refusal_reason(mod, _reply(action="celebrate"))
    assert "date_kind" in _refusal_reason(mod, _reply(date_kind="happened"))
    assert "date_kind" in _refusal_reason(mod, _reply(date_kind=None))            # a date needs its kind
    assert "actor_branch" in _refusal_reason(mod, _reply(actor_branch=7))
    assert "actor_branch" in _refusal_reason(mod, _reply(actor_branch="  "))
    assert "key_numbers" in _refusal_reason(mod, _reply(key_numbers=[[300, "rupiah"]]))
    assert "is_roundup" in _refusal_reason(mod, _reply(is_roundup="ya"))
    assert _refusal_reason(mod, "not json at all")
    assert _refusal_reason(mod, "[]")


def test_ac1_relative_dates_resolve_against_the_publication_time_as_in_sys255():
    mod = _load()
    assert mod.parse_frame_v2(_reply(event_date="besok", date_kind="scheduled"), T0, CANDIDATES).event_date == \
        "2026-11-17"


def test_ac1_the_prompt_lists_the_candidates_the_publication_date_and_the_closed_lists():
    mod = _load()
    row = SimpleNamespace(sitemap_id=7, source="KOMPAS", published_at=T0, title="BCA umumkan dividen",
                          body="BCA umumkan dividen Rp 300 per saham besok.", lead="BCA umumkan dividen",
                          entities={33: "Bank Central Asia", 44: "Otoritas Jasa Keuangan"})
    prompt = mod.frame_prompt_v2(row, {33: "Bank Central Asia", 44: "Otoritas Jasa Keuangan"})
    assert "2026-11-16" in prompt and "BCA umumkan dividen" in prompt
    assert "33" in prompt and "Bank Central Asia" in prompt and "44" in prompt and "Otoritas Jasa Keuangan" in prompt
    assert all(a in prompt for a in mod.ACTIONS) and all(k in prompt for k in mod.DATE_KINDS)


# ── AC2: frame_conflict_v2 and the two moment rules ──────────────────────────────────────────────

def _f(mod, **over):
    base = dict(actor_id=33, actor_branch=None, action="announce", event_date="2026-11-17", date_kind="occurred",
                key_numbers=[], is_roundup=False)
    base.update(over)
    return mod.FrameV2(**base)


def _c(mod, a, b, pa=PUB, pb=PUB):
    return mod.frame_conflict_v2(a, b, pa, pb)


def test_ac2_identical_frames_never_conflict():
    mod = _load()
    assert _c(mod, _f(mod), _f(mod)) is None


def test_ac2_an_occurred_date_conflicts_at_a_gap_of_two_days_not_one():
    mod = _load()
    assert _c(mod, _f(mod), _f(mod, event_date="2026-11-18")) is None
    assert _c(mod, _f(mod), _f(mod, event_date="2026-11-19")) == "conflicting_event_date"
    assert _c(mod, _f(mod, event_date="2026-11-19"), _f(mod)) == "conflicting_event_date"


@pytest.mark.parametrize("kind", ["scheduled", "deadline", "target"])
def test_ac2_a_scheduled_deadline_or_target_date_conflicts_at_any_gap(kind):
    mod = _load()
    assert _c(mod, _f(mod, date_kind=kind), _f(mod, date_kind=kind, event_date="2026-11-18")) == \
        "conflicting_event_date"
    assert _c(mod, _f(mod, date_kind=kind), _f(mod, date_kind=kind)) is None


def test_ac2_dates_of_two_date_kinds_never_conflict():
    mod = _load()
    assert _c(mod, _f(mod), _f(mod, date_kind="scheduled", event_date="2026-12-30")) is None


def test_ac2_a_date_outside_publication_minus_60_and_plus_120_days_is_missing():
    mod = _load()
    inside_low, outside_low = (PUB - timedelta(days=60)).isoformat(), (PUB - timedelta(days=61)).isoformat()
    inside_high, outside_high = (PUB + timedelta(days=120)).isoformat(), (PUB + timedelta(days=121)).isoformat()
    assert _c(mod, _f(mod), _f(mod, event_date=inside_low)) == "conflicting_event_date"
    assert _c(mod, _f(mod), _f(mod, event_date=outside_low)) is None
    assert _c(mod, _f(mod, date_kind="target"), _f(mod, date_kind="target", event_date=inside_high)) == \
        "conflicting_event_date"
    assert _c(mod, _f(mod, date_kind="target"), _f(mod, date_kind="target", event_date=outside_high)) is None
    # a year typo is missing on its own article's publication date, whichever side it is on
    assert _c(mod, _f(mod, event_date="2025-11-17"), _f(mod)) is None
    # the window is each frame's own publication date: 2026-11-17 is inside the first, outside the second
    late = PUB + timedelta(days=200)
    assert _c(mod, _f(mod), _f(mod, event_date="2026-12-01"), PUB, late) is None


def test_ac2_different_actor_needs_two_different_non_null_ids():
    mod = _load()
    assert _c(mod, _f(mod, actor_id=33), _f(mod, actor_id=44)) == "different_actor"
    assert _c(mod, _f(mod, actor_id=33), _f(mod, actor_id=None)) is None
    assert _c(mod, _f(mod, actor_id=None), _f(mod, actor_id=None)) is None
    assert _c(mod, _f(mod, actor_id=33), _f(mod, actor_id=33)) is None


def test_ac2_one_id_with_two_branches_sharing_no_token_is_a_different_actor():
    mod = _load()
    a = _f(mod, actor_branch="Sulawesi Barat")
    assert _c(mod, a, _f(mod, actor_branch="Jawa Timur")) == "different_actor"
    assert _c(mod, a, _f(mod, actor_branch="sulawesi tenggara")) is None      # a shared token ("sulawesi")
    assert _c(mod, a, _f(mod, actor_branch=None)) is None                       # a missing branch never conflicts
    assert _c(mod, _f(mod, actor_id=None, actor_branch="Sulawesi Barat"),
              _f(mod, actor_id=None, actor_branch="Jawa Timur")) is None        # no id: no branch comparison
    assert _c(mod, _f(mod, actor_id=33, actor_branch="Sulawesi Barat"),
              _f(mod, actor_id=None, actor_branch="Jawa Timur")) is None        # one frame without an id


def test_ac2_different_action_needs_two_different_classes_neither_other():
    mod = _load()
    assert _c(mod, _f(mod, action="announce"), _f(mod, action="decide")) == "different_action"      # statement/act
    assert _c(mod, _f(mod, action="announce"), _f(mod, action="report_figures")) == "different_action"
    assert _c(mod, _f(mod, action="arrest"), _f(mod, action="report_figures")) == "different_action"
    assert _c(mod, _f(mod, action="announce"), _f(mod, action="warn")) is None       # both statements
    assert _c(mod, _f(mod, action="decide"), _f(mod, action="meet")) is None         # both acts
    assert _c(mod, _f(mod, action="other"), _f(mod, action="decide")) is None
    assert _c(mod, _f(mod, action="other"), _f(mod, action="other")) is None
    classes = mod.ACTION_CLASS
    assert {k for k, v in classes.items() if v == "statement"} == {"announce", "state", "respond", "warn", "propose"}
    assert {k for k, v in classes.items() if v == "act"} == {"decide", "meet", "visit", "arrest", "charge", "rule",
                                                             "appoint", "launch"}
    assert {k for k, v in classes.items() if v == "figures"} == {"report_figures"}
    assert "other" not in classes


def test_ac2_numbers_roundups_and_missing_slots_follow_sys255():
    mod = _load()
    n300, n500 = [[300, "rupiah", "dividen per saham"]], [[500, "rupiah", "dividen per saham"]]
    assert _c(mod, _f(mod, key_numbers=n300), _f(mod, key_numbers=n500)) == "conflicting_number"
    assert _c(mod, _f(mod, key_numbers=n300), _f(mod, key_numbers=[[500, "persen", "kenaikan"]])) is None
    assert _c(mod, _f(mod, key_numbers=n300), _f(mod, key_numbers=[])) is None
    assert _c(mod, _f(mod, is_roundup=True), _f(mod, actor_id=44, action="decide")) is None
    # several conflicts: SYS-255's order, date, number, actor, action
    assert _c(mod, _f(mod), _f(mod, actor_id=44, event_date="2026-12-30", action="decide")) ==         "conflicting_event_date"
    assert _c(mod, _f(mod), _f(mod, actor_id=44, action="decide")) == "different_actor"
    blank = dict(actor_id=None, actor_branch=None, action="other", event_date=None, date_kind=None, key_numbers=[])
    assert _c(mod, _f(mod, **blank), _f(mod, **blank)) is None


def _m(mod, *frames):
    return [(f, PUB) for f in frames]


def test_ac2_moment_split_any_splits_when_one_pair_conflicts():
    mod = _load()
    same, odd = _f(mod), _f(mod, actor_id=44)
    assert mod.moment_split_any(_m(mod, same, same, same)) is None
    assert mod.moment_split_any(_m(mod, same, same, odd)) == "different_actor"
    assert mod.moment_split_any(_m(mod, same)) is None and mod.moment_split_any([]) is None


def test_ac2_moment_split_consensus_needs_a_member_in_conflict_with_more_than_half_of_the_others():
    mod = _load()
    same, odd = _f(mod), _f(mod, actor_id=44)
    # one odd member conflicts with both others of three members: split
    assert mod.moment_split_consensus(_m(mod, same, same, odd)) == "different_actor"
    # a 2-member moment: its pair
    assert mod.moment_split_consensus(_m(mod, same, odd)) == "different_actor"
    assert mod.moment_split_consensus(_m(mod, same, same)) is None
    # a chain a~b, b~c conflicts only a-c: each member conflicts with at most 1 of 2 others -> no split
    a, b, c = _f(mod, event_date="2026-11-17"), _f(mod, event_date="2026-11-18"), _f(mod, event_date="2026-11-19")
    assert mod.moment_split_any(_m(mod, a, b, c)) == "conflicting_event_date"
    assert mod.moment_split_consensus(_m(mod, a, b, c)) is None
    # four members: the odd one conflicts with 3 of 3; two odd ones conflict with each other and the 2 regular
    assert mod.moment_split_consensus(_m(mod, same, same, same, odd)) == "different_actor"
    assert mod.moment_split_consensus(_m(mod, same, same, odd, _f(mod, actor_id=55))) == "different_actor"
    # exactly half is not more than half: the odd member conflicts with 1 of 2 others
    third = _f(mod, actor_id=None)
    assert mod.moment_split_consensus(_m(mod, same, odd, third)) is None


# ── AC3: the dev B run ───────────────────────────────────────────────────────────────────────────

def test_ac3_max_usd_is_one_dollar_fifty():
    assert _load().MAX_USD <= 1.50


def test_ac3_the_draw_the_sample_and_the_bars_are_the_ticket_s():
    mod = _load()
    assert mod.SEED == 20261201 and mod.PURITY_SAMPLE == 200
    assert mod.KEEP_MIXED_LOWER == 0.50 and mod.KEEP_PURE_UPPER == 0.20


def test_ac3_every_db_read_is_read_only():
    mod = _load()
    db = _FakeDB()
    mod.load_dev_b_dataset(db, [{"entity_id": TARGET, "name": "BCA", "tier": "top", "mentions": 1500}], {1}, {},
                           lambda rows: {})
    assert db.sessions, "SYS-258 AC3: the dataset read opened no session"
    for queries in db.sessions:
        assert queries and "SET TRANSACTION READ ONLY" in queries[0].upper(), \
            f"SYS-258 AC3: a session read without SET TRANSACTION READ ONLY first: {queries[:1]}"
    db = _FakeDB()
    mod.load_rows_by_ids(db, [1, 2])
    assert db.sessions and all("SET TRANSACTION READ ONLY" in q[0].upper() for q in db.sessions)


def _inputs(tmp_path):
    rows_by_entity, rows_by_id, event_types, vecs, sentinels = _inputs255(tmp_path)
    for fname in EXTRA_FROZEN:
        content = f"FROZEN_SENTINEL::{fname}\n"
        (tmp_path / fname).write_text(content, encoding="utf-8")
        sentinels[fname] = content
    return rows_by_entity, rows_by_id, event_types, vecs, sentinels


def _frames(mod, split_moment_one=True):
    kw = dict(actor_branch=None, key_numbers=[], is_roundup=False)
    return {
        1: mod.FrameV2(actor_id=TARGET, action="announce", event_date="2026-11-17", date_kind="occurred", **kw),
        2: mod.FrameV2(actor_id=TARGET, action="announce", event_date="2026-11-27" if split_moment_one
                       else "2026-11-17", date_kind="occurred", **kw),
        3: mod.FrameV2(actor_id=None, action="other", event_date=None, date_kind=None, **kw),
        4: mod.FrameV2(actor_id=TARGET, action="launch", event_date="2026-11-20", date_kind="occurred", **kw),
        5: mod.FrameV2(actor_id=TARGET, action="launch", event_date="2026-11-20", date_kind="occurred", **kw),
        # dev A (report only): 11/12 a mixed moment with two actors, 13/14 a pure one
        11: mod.FrameV2(actor_id=TARGET, action="announce", event_date=None, date_kind=None, **kw),
        12: mod.FrameV2(actor_id=44, action="announce", event_date=None, date_kind=None, **kw),
        13: mod.FrameV2(actor_id=TARGET, action="decide", event_date=None, date_kind=None, **kw),
        14: mod.FrameV2(actor_id=TARGET, action="decide", event_date=None, date_kind=None, **kw),
    }


def _frame_fn(mod, frames, usage_log=None, cost=0.0, key="eval:deepseek-v4-flash", missing=(), attempts=None):
    """frame_fn(tracker, row, log_usage) -> (FrameV2 | None, refusal reason | None, attempts)."""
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


def _dev_a(rows_by_id):
    rows_a = {i: _row(i, 0.0 + i, "KOMPAS", "RUPS BCA" if i in (11, 12) else "BCA luncurkan layanan", "Lead BCA.")
              for i in (11, 12, 13, 14)}
    rows_by_id_a = dict(rows_a)
    moments = [{"key": "a1", "entity_name": "BCA", "n_articles": 2, "panel": "mixed", "sids": [11, 12]},
               {"key": "a2", "entity_name": "BCA", "n_articles": 2, "panel": "pure", "sids": [13, 14]}]
    return {"moments": moments, "rows_by_id": rows_by_id_a}


def _run(mod, tmp_path, inputs, frame_fn, usage_log, panel_cost=0.0, max_usd=1.50, pair_factory=None,
         purity_sample=2, dev_a=None, dev_a_entity_ids=frozenset({999})):
    rows_by_entity, rows_by_id, event_types, vecs = inputs[:4]

    def log_usage(api, inp, out, usd):
        usage_log.append((api, inp, out, usd))

    def make_panels(tracker, log_fn):
        return (_FakePanel(tracker, usage_log, panel_cost),)

    return mod.run_frames_v2(rows_by_entity, rows_by_id, event_types, vecs, out_dir=str(tmp_path),
                             make_pair_judge=pair_factory or _pair_factory(), make_panels=make_panels,
                             frame_fn=frame_fn, log_usage=log_usage, dev_a=dev_a, dev_a_entity_ids=dev_a_entity_ids,
                             max_usd=max_usd, purity_sample=purity_sample)


def test_ac3_frozen_files_untouched_and_report_written(tmp_path):
    mod = _load()
    inputs = _inputs(tmp_path)
    usage_log = []
    report = _run(mod, tmp_path, inputs, _frame_fn(mod, _frames(mod), usage_log, cost=0.001), usage_log)
    for fname, content in inputs[4].items():
        assert (tmp_path / fname).read_text(encoding="utf-8") == content, f"SYS-258 AC3: wrote frozen {fname}"
    out = tmp_path / REPORT
    assert out.exists(), f"SYS-258 AC3: {REPORT} not written"
    assert set(json.loads(out.read_text(encoding="utf-8"))["arms"]) == {"any", "consensus"}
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
        mod.run_frames_v2(rows_by_entity, rows_by_id, event_types, vecs, out_dir=str(tmp_path),
                          make_pair_judge=_pair_factory(), make_panels=lambda t, l: (_FakePanel(t, []),),
                          frame_fn=frame_fn, log_usage=log_usage, dev_a=None, dev_a_entity_ids={999},
                          max_usd=1.50, purity_sample=2)
    assert not [s for s in seen if not s.startswith("eval:")], seen


def test_ac3_spend_stops_at_one_dollar_fifty_and_the_unframed_articles_are_incomplete(tmp_path):
    mod = _load()
    usage_log = []
    report = _run(mod, tmp_path, _inputs(tmp_path), _frame_fn(mod, _frames(mod), usage_log, cost=0.90), usage_log)
    assert sum(u[3] for u in usage_log) <= 1.50
    assert report["spend_usd"]["total"] <= 1.50
    assert report["incomplete"] and mod.exit_status(report) == 1
    assert report["decision"] not in ("KEEP", "KILL")


def test_ac3_an_article_without_a_parsed_frame_is_listed_and_the_run_exits_1(tmp_path):
    mod = _load()
    usage_log = []
    report = _run(mod, tmp_path, _inputs(tmp_path), _frame_fn(mod, _frames(mod), usage_log, missing={2}), usage_log)
    assert report["incomplete"], "SYS-258 AC3: an article with no parsed frame left incomplete == []"
    assert any("2" in str(stage) for stage in report["incomplete"])
    assert 2 in [int(s) for s in report["frames_unparsed"]]
    assert mod.exit_status(report) == 1
    assert report["decision"] not in ("KEEP", "KILL"), "SYS-258 AC3: a partly framed sample was decided"


def test_ac3_a_dev_b_draw_that_shares_an_entity_with_dev_a_exits_2_before_any_spend(tmp_path):
    mod = _load()
    usage_log = []
    inputs = _inputs(tmp_path)
    report = _run(mod, tmp_path, inputs, _frame_fn(mod, _frames(mod), usage_log, cost=0.01), usage_log,
                  dev_a_entity_ids={TARGET, 999})
    assert mod.exit_status(report) == 2
    assert TARGET in report["overlap"]
    assert usage_log == [] and not (tmp_path / REPORT).exists(), "an overlapping draw was run"


def test_ac3_a_clean_run_exits_0(tmp_path):
    mod = _load()
    report = _run(mod, tmp_path, _inputs(tmp_path), _frame_fn(mod, _frames(mod), None), [])
    assert report["incomplete"] == [] and mod.exit_status(report) == 0


# ── AC4: the per-arm numbers and the decision ────────────────────────────────────────────────────

def test_ac4_each_arm_reports_the_split_counts_their_bounds_and_the_reasons(tmp_path):
    mod = _load()
    report = _run(mod, tmp_path, _inputs(tmp_path), _frame_fn(mod, _frames(mod), None), [])
    assert (report["mixed_n"], report["pure_n"]) == (1, 1)            # {1,2} mixed by the fake panel, {4,5} pure
    for name in ("any", "consensus"):
        arm = report["arms"][name]
        assert (arm["mixed_split"], arm["mixed_n"], arm["pure_split"], arm["pure_n"]) == (1, 1, 0, 1)
        assert arm["mixed_split_by_reason"] == {"conflicting_event_date": 1} and arm["pure_split_by_reason"] == {}
        assert arm["mixed_lower"] == pytest.approx(1.0 - jp.wilson_upper(0, 1))
        assert arm["pure_upper"] == pytest.approx(jp.wilson_upper(0, 1))
        assert arm["decision"] in ("KEEP", "KILL")
    assert report["frame_refusal_rate"] == 0.0 and "total" in report["spend_usd"]


def test_ac4_a_pure_moment_the_frames_split_is_counted_among_the_pure(tmp_path):
    mod = _load()
    frames = _frames(mod)
    frames[5] = frames[5]._replace(actor_id=44)
    report = _run(mod, tmp_path, _inputs(tmp_path), _frame_fn(mod, frames, None), [])
    assert report["arms"]["any"]["pure_split"] == 1
    assert report["arms"]["any"]["pure_split_by_reason"] == {"different_actor": 1}


def test_ac4_the_refusal_rate_counts_refused_attempts(tmp_path):
    mod = _load()
    report = _run(mod, tmp_path, _inputs(tmp_path), _frame_fn(mod, _frames(mod), None, attempts={1: 3, 2: 2}), [])
    # four articles in the sampled moments: attempts 3 + 2 + 1 + 1 = 7, refused = attempts - parsed = 3
    assert report["frame_attempts"] == 7 and report["frame_refused_attempts"] == 3
    assert report["frame_refusal_rate"] == pytest.approx(3 / 7)


@pytest.mark.parametrize("mixed_split,mixed_n,pure_split,pure_n,expected", [
    (26, 26, 0, 174, "KEEP"),
    (24, 26, 20, 174, "KEEP"),
    (10, 26, 0, 174, "KILL"),      # the mixed lower bound is below 0.50
    (26, 26, 40, 174, "KILL"),     # the pure upper bound is above 0.20
    (0, 0, 0, 10, "KILL"),         # nothing mixed to split: no lower bound to clear
])
def test_ac4_keep_needs_the_mixed_lower_bound_at_half_and_the_pure_upper_bound_at_a_fifth(
        mixed_split, mixed_n, pure_split, pure_n, expected):
    mod = _load()
    assert mod.decide_arm(mixed_split, mixed_n, pure_split, pure_n) == expected


def test_ac4_the_bounds_are_the_one_sided_wilson_bounds_at_the_edge():
    mod = _load()
    # find the smallest mixed count of 26 whose lower bound reaches 0.50 and test both sides of it
    k = next(k for k in range(27) if 1.0 - jp.wilson_upper(26 - k, 26) >= 0.50)
    assert mod.decide_arm(k, 26, 0, 174) == "KEEP" and mod.decide_arm(k - 1, 26, 0, 174) == "KILL"
    u = max(j for j in range(175) if jp.wilson_upper(j, 174) <= 0.20)
    assert mod.decide_arm(26, 26, u, 174) == "KEEP" and mod.decide_arm(26, 26, u + 1, 174) == "KILL"


def test_ac4_each_arm_s_decision_is_printed_and_the_spend_too(tmp_path, capsys):
    mod = _load()
    report = _run(mod, tmp_path, _inputs(tmp_path), _frame_fn(mod, _frames(mod), None), [])
    out = capsys.readouterr().out
    for name in ("any", "consensus"):
        assert any(name in line and report["arms"][name]["decision"] in line for line in out.splitlines()), out
    assert "spend" in out and "refusal" in out.lower()


def test_ac4_dev_a_is_reported_with_the_same_rules_and_gates_nothing(tmp_path):
    mod = _load()
    inputs = _inputs(tmp_path)
    dev_a = _dev_a(inputs[1])
    report = _run(mod, tmp_path, inputs, _frame_fn(mod, _frames(mod), None), [], dev_a=dev_a)
    a = report["dev_a"]
    for name in ("any", "consensus"):
        assert (a["arms"][name]["mixed_split"], a["arms"][name]["mixed_n"]) == (1, 1)
        assert (a["arms"][name]["pure_split"], a["arms"][name]["pure_n"]) == (0, 1)
        assert a["arms"][name]["mixed_split_by_reason"] == {"different_actor": 1}
    # the decision on dev B is the same with or without dev A
    plain = _run(mod, tmp_path, inputs, _frame_fn(mod, _frames(mod), None), [])
    assert {n: report["arms"][n]["decision"] for n in report["arms"]} == \
        {n: plain["arms"][n]["decision"] for n in plain["arms"]}


def test_ac4_a_dev_a_article_without_a_frame_makes_the_run_incomplete(tmp_path):
    mod = _load()
    inputs = _inputs(tmp_path)
    report = _run(mod, tmp_path, inputs, _frame_fn(mod, _frames(mod), None, missing={12}), [], dev_a=_dev_a(inputs[1]))
    assert mod.exit_status(report) == 1 and 12 in [int(s) for s in report["frames_unparsed"]]


def test_ac4_fewer_non_singleton_moments_than_the_sample_makes_the_run_incomplete(tmp_path):
    mod = _load()
    report = _run(mod, tmp_path, _inputs(tmp_path), _frame_fn(mod, _frames(mod), None), [], purity_sample=3)
    assert mod.exit_status(report) == 1 and report["decision"] == "INCOMPLETE"
    assert any("2" in s and "3" in s for s in report["incomplete"]), report["incomplete"]

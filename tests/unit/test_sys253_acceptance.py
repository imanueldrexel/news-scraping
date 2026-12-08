"""SYS-253 (#540): the SYS-249 dev search must report arms whose pair-judge merges stopped part-way."""
import inspect
import re

import pytest

from newscrawler.core import event_moments as em
from tests.unit import test_sys249_acceptance as t249

ARMS = [
    {"name": "arm_a", "max_span_hours": 72.0, "evorg2": False, "cut": 0.00},
    {"name": "arm_b", "max_span_hours": 72.0, "evorg2": False, "cut": 0.00},
]


def _run(tmp_path, judge_for_arm):
    """`judge_for_arm(arm_index, calls)` -> verdict fn; the factory is built once per arm, in arm order."""
    mod = t249._load_search()
    rows_by_entity, rows_by_id, event_types, vecs, _, anchor_items, anchors = t249._build_fake_search_inputs(tmp_path)
    usage_log = []
    built = []

    def make_pair_judge(tracker, log_fn):
        idx = len(built)
        built.append(idx)
        return judge_for_arm(idx), (lambda: 0.0)

    def make_panels(tracker, log_fn):
        return (t249._FakePanel("fake-moment", "pure", 0.001, usage_log, tracker),
                t249._FakePanel("fake-label", "supported", 0.001, usage_log, tracker))

    def label_fn(tracker, key, entity_name, arts, log_fn):
        return f"{entity_name} umumkan dividen", False, None

    return mod.run_search(
        rows_by_entity, rows_by_id, event_types, vecs, out_dir=str(tmp_path),
        make_pair_judge=make_pair_judge, make_panels=make_panels, label_fn=label_fn,
        anchors=anchors, anchor_items=anchor_items, log_usage=lambda *a: usage_log.append(a),
        arms=ARMS, max_usd=3.00,
    )


@pytest.mark.parametrize("stop_idx", [0, 1])
@pytest.mark.parametrize("exc", [em.BudgetSpent("arm cap"), RuntimeError("APIConnectionError")])
def test_ac1_stopped_arm_is_named_incomplete_and_cannot_win(tmp_path, exc, stop_idx):
    stop_name, ok_name = ARMS[stop_idx]["name"], ARMS[1 - stop_idx]["name"]

    def judge_for_arm(idx):
        def _j(card_a, card_b):
            if idx == stop_idx:
                raise exc
            return "same"
        return _j

    report = _run(tmp_path, judge_for_arm)
    by_name = {s["name"]: s for s in report["arms"]}
    stopped = by_name[stop_name]
    assert stopped["merge_stopped_components"] >= 1
    assert stopped["merge_unjudged_proposals"] >= 1
    assert by_name[ok_name]["merge_stopped_components"] == 0
    named = [line for line in report["incomplete"] if stop_name in line]
    assert named, f"stopped arm not named in incomplete: {report['incomplete']}"
    assert str(stopped["merge_stopped_components"]) in named[0]
    assert str(stopped["merge_unjudged_proposals"]) in named[0]
    assert report["winner"]["name"] == ok_name, "an arm with stopped merges cannot be the winner"

    # main() exits 1 whenever the report names an incomplete stage
    from tests.unit.test_sys249_acceptance import SEARCH_SCRIPT
    src = open(SEARCH_SCRIPT, encoding="utf-8").read()
    assert re.search(r'return 1 if report\["incomplete"\] else 0', src)


def test_ac1_every_arm_stopped_still_reports_incomplete(tmp_path):
    def judge_for_arm(idx):
        def _j(card_a, card_b):
            raise em.BudgetSpent("arm cap")
        return _j

    report = _run(tmp_path, judge_for_arm)
    assert all(s["merge_stopped_components"] >= 1 for s in report["arms"])
    for name in ("arm_a", "arm_b"):
        assert any(name in line for line in report["incomplete"]), report["incomplete"]


def test_ac2_complete_arms_report_zero_stopped_and_no_incomplete(tmp_path):
    report = _run(tmp_path, lambda idx: (lambda card_a, card_b: "same"))
    assert [s["merge_stopped_components"] for s in report["arms"]] == [0, 0]
    assert report["incomplete"] == []
    assert inspect.signature(t249._load_search)  # fixture sanity

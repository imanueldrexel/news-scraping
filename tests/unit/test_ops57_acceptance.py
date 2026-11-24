"""OPS-57 (#515, ADR-036): the judge panel's entity-timeline tasks `event_pair`, `moment` and `moment_label`, and
constructed anchors (a splice of two events = mixed, a syndicated copy group = pure). Anchors, verdicts and the
judges' replies are built by hand; no DB, no model call."""
import re

import pytest

from newscrawler.core import judge_panel as jp
from newscrawler.core.extraction_provider import Completion

SAFE = {"event_pair": "undecided", "moment": "mixed", "moment_label": "unsupported"}


def _task(name):
    assert name in jp.TASKS, f"judge_panel has no {name!r} task"
    return jp.TASKS[name]


def _article(day, source, headline):
    return {"date": f"2026-11-{day:02d}", "source": source, "headline": headline, "lead": f"{headline}. Isi berita."}


ITEMS = {
    "event_pair": {"a": _article(20, "KOMPAS", "Prabowo tiba di Beijing"),
                   "b": _article(20, "DETIK", "Prabowo bertemu Xi Jinping")},
    "moment": {"entity": "Prabowo Subianto",
               "members": [_article(20, "KOMPAS", "Prabowo tiba di Beijing"),
                           _article(21, "DETIK", "Prabowo bertemu Xi Jinping")]},
    "moment_label": {"entity": "Prabowo Subianto", "label": "Kunjungan Prabowo ke Beijing",
                     "members": [_article(20, "KOMPAS", "Prabowo tiba di Beijing")]},
}


class FakeJudge:
    def __init__(self, name, text):
        self.name, self.text, self.priced = name, text, True

    def complete(self, prompt):
        return Completion(self.text, 100, 10)


def _answer_cases(task):
    first, second = task.labels
    return [(first, second), (second, first), (first, "unsure"), ("unsure", second), (first, None), (None, None)]


@pytest.mark.parametrize("name", sorted(SAFE))
def test_ac1_disagreement_unsure_or_unparseable_is_the_safe_label_naming_both_answers(name):
    task = _task(name)
    assert task.failing == SAFE[name]
    for a, b in _answer_cases(task):
        verdict = jp.combine(task, {"deepseek": a, "glm": b})
        assert verdict.label == SAFE[name], (a, b, verdict)
        assert "deepseek" in verdict.reason and "glm" in verdict.reason, verdict.reason
        assert repr(a) in verdict.reason and repr(b) in verdict.reason, verdict.reason


@pytest.mark.parametrize("name", sorted(SAFE))
def test_ac1_agreeing_judges_give_that_label(name):
    task = _task(name)
    for label in task.labels:
        assert jp.combine(task, {"deepseek": label, "glm": label}).label == label


@pytest.mark.parametrize("name", sorted(SAFE))
def test_ac1_the_panel_prompts_each_task_and_an_unparseable_reply_is_the_safe_label(name):
    task = _task(name)
    agreeing = '{"label": "%s", "why": "x"}' % task.labels[0]
    panel = jp.Panel(task, [FakeJudge("deepseek", agreeing), FakeJudge("glm", "not json")], log_usage=lambda *a: None)
    verdict = panel.judge(ITEMS[name], key="k")
    assert verdict.label == SAFE[name] and "deepseek" in verdict.reason and "glm" in verdict.reason
    agree = jp.Panel(task, [FakeJudge("deepseek", agreeing), FakeJudge("glm", agreeing)], log_usage=lambda *a: None)
    assert agree.judge(ITEMS[name], key="k").label == task.labels[0]
    prompt = task.prompt("GUIDE", ITEMS[name])
    assert "GUIDE" in prompt and "Prabowo" in prompt


def _constructed(spliced, pure, labeller="constructed"):
    """`spliced` mixed anchors (rule `splice`) and `pure` pure ones (rule `syndicated`), each judged as labelled."""
    anchors = [jp.Anchor(f"s{i}", "mixed", labeller, "splice") for i in range(spliced)]
    anchors += [jp.Anchor(f"p{i}", "pure", labeller, "syndicated") for i in range(pure)]
    return anchors, {a.item_id: jp.Verdict(a.label, "") for a in anchors}


def _scores(k, n):
    return [jp.Verdict("mixed" if i < k else "pure", "") for i in range(n)]


def test_ac2_constructed_anchors_are_known_label_and_every_line_says_constructed_anchored(capsys):
    task = _task("moment")
    anchors, verdicts = _constructed(25, 25)
    calibration = jp.calibrate(task, verdicts, anchors)
    assert calibration.n == 50 and calibration.failing_n == 25 and calibration.failing_found == 25
    assert not calibration.delegate_only

    result = jp.scored_run(task, _scores(2, 100), 0.10, calibration)
    assert result != "uncalibrated"
    jp.report_calibration(task, verdicts, anchors)
    lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert len(lines) >= 3, lines
    for line in lines:
        assert "constructed-anchored" in line, line
        assert "delegate-anchored" not in line, line


def test_ac2_delegate_anchors_still_say_delegate_anchored(capsys):
    task = _task("moment")
    anchors, verdicts = _constructed(25, 25, labeller="delegate")
    calibration = jp.calibrate(task, verdicts, anchors)
    assert calibration.delegate_only
    jp.scored_run(task, _scores(2, 100), 0.10, calibration)
    out = capsys.readouterr().out
    assert "delegate-anchored" in out and "constructed-anchored" not in out


@pytest.mark.parametrize("spliced, pure, missing", [(13, 40, r"\b7\b[^\n]*\bmixed\b|\bmixed\b[^\n]*\b7\b"),
                                                     (40, 12, r"\b8\b[^\n]*\bpure\b|\bpure\b[^\n]*\b8\b")])
def test_ac3_a_moment_task_short_of_20_spliced_or_20_pure_is_uncalibrated_naming_the_missing_count(
        capsys, spliced, pure, missing):
    task = _task("moment")
    anchors, verdicts = _constructed(spliced, pure)
    calibration = jp.calibrate(task, verdicts, anchors)
    assert calibration.agreement == 1.0 and calibration.n >= jp.MIN_ANCHORS
    assert jp.scored_run(task, _scores(0, 100), 0.10, calibration) == "uncalibrated"
    out = capsys.readouterr().out
    assert "uncalibrated" in out and "PASS" not in out
    assert "missing" in out, out
    assert re.search(missing, out), out


def test_ac3_twenty_of_each_is_enough_to_score(capsys):
    task = _task("moment")
    anchors, verdicts = _constructed(20, 20)
    result = jp.scored_run(task, _scores(2, 100), 0.10, jp.calibrate(task, verdicts, anchors))
    assert result != "uncalibrated" and result.n == 100
    assert "missing" not in capsys.readouterr().out

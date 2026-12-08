"""OPS-53 (#509, ADR-035): the frozen two-family judge panel. Strict combination of the two judges' answers, the
conservative one-sided 95% Wilson bound against a bar, and the calibration gate on the task's anchor rows."""
import pytest

from newscrawler.core.extraction_provider import Completion

try:
    from newscrawler.core import judge_panel as _built
except ImportError:
    _built = None


class _Module:
    """newscrawler.core.judge_panel, read when a test runs, so a red run fails on an assert, not at import."""

    def __getattr__(self, name):
        assert _built is not None, "newscrawler.core.judge_panel is not built"
        return getattr(_built, name)


jp = _Module()
TASK_FAILING = "noise"   # jp.RAIL: labels ok / noise, and a failure is noise

class FakeJudge:
    def __init__(self, name, text):
        self.name, self.text, self.priced = name, text, True

    def complete(self, prompt):
        return Completion(self.text, 100, 10)


def _verdicts(k, n):
    return [jp.Verdict(TASK_FAILING if i < k else "ok", "") for i in range(n)]


def _calibrated(n=40, labeller="owner"):
    # 10 failing-label rows the panel finds: an all-"ok" sheet no longer calibrates (OPS-55)
    anchors = [jp.Anchor(str(i), TASK_FAILING if i < 10 else "ok", labeller) for i in range(n)]
    return jp.calibrate(jp.RAIL, {a.item_id: jp.Verdict(a.label, "") for a in anchors}, anchors)


@pytest.mark.parametrize("a, b", [("ok", "noise"), ("noise", "ok"), ("ok", "unsure"), ("unsure", "ok"),
                                  ("ok", None), (None, "ok"), (None, None)])
def test_ac1_a_disagreement_unsure_or_unparseable_answer_is_the_failing_label_naming_both(a, b):
    verdict = jp.combine(jp.RAIL, {"deepseek": a, "gemini": b})
    assert verdict.label == TASK_FAILING
    assert "deepseek" in verdict.reason and "gemini" in verdict.reason
    assert repr(a) in verdict.reason and repr(b) in verdict.reason


@pytest.mark.parametrize("label", ["ok", "noise"])
def test_ac1_agreeing_judges_give_that_label(label):
    assert jp.combine(jp.RAIL, {"deepseek": label, "gemini": label}).label == label


def test_ac1_the_panel_reads_each_judges_reply_and_an_unparseable_one_fails():
    panel = jp.Panel(jp.RAIL, [FakeJudge("deepseek", '{"label": "ok"}'), FakeJudge("gemini", "not json")],
                     log_usage=lambda *a: None)
    verdict = panel.judge({"anchor": "A", "anchor_type": "PERSON", "other": "B", "evidence": "x"})
    assert verdict.label == TASK_FAILING and "deepseek" in verdict.reason and "gemini" in verdict.reason
    agree = jp.Panel(jp.RAIL, [FakeJudge("deepseek", '{"label": "ok"}'), FakeJudge("gemini", '{"label": "ok"}')],
                     log_usage=lambda *a: None)
    assert agree.judge({"anchor": "A", "anchor_type": "PERSON", "other": "B", "evidence": "x"}).label == "ok"


def test_ac2_wilson_bound_three_of_100_fails_a_095_bar_and_eight_of_300_passes(capsys):
    assert round(jp.wilson_upper(3, 100), 3) == 0.073
    result = jp.scored_run(jp.RAIL, _verdicts(3, 100), 0.05, _calibrated())
    out = capsys.readouterr().out
    assert not result.passed
    assert "3" in out and "100" in out and "0.030" in out and "0.073" in out and "FAIL" in out and "PASS" not in out

    result = jp.scored_run(jp.RAIL, _verdicts(8, 300), 0.05, _calibrated())
    out = capsys.readouterr().out
    assert result.passed and result.k == 8 and result.n == 300
    assert "8" in out and "300" in out and "0.027" in out and f"{jp.wilson_upper(8, 300):.3f}" in out
    assert "PASS" in out and "FAIL" not in out


def test_ac3_low_agreement_or_fewer_than_30_owner_rows_refuses_as_uncalibrated(capsys):
    anchors = [jp.Anchor(str(i), "ok", "owner") for i in range(40)]
    panel = {a.item_id: jp.Verdict("ok" if i < 35 else "noise", "") for i, a in enumerate(anchors)}  # 35/40 = 0.875
    calibration = jp.calibrate(jp.RAIL, panel, anchors)
    assert calibration.agreement == pytest.approx(0.875)
    assert jp.scored_run(jp.RAIL, _verdicts(0, 300), 0.05, calibration) == "uncalibrated"
    out = capsys.readouterr().out
    assert "uncalibrated" in out and "0.875" in out and "PASS" not in out

    few = _calibrated(n=29)
    assert few.agreement == 1.0
    assert jp.scored_run(jp.RAIL, _verdicts(0, 300), 0.05, few) == "uncalibrated"
    out = capsys.readouterr().out
    assert "uncalibrated" in out and "1.000" in out and "PASS" not in out


def test_ac3_delegate_only_anchors_print_delegate_anchored_on_every_result_line(capsys):
    result = jp.scored_run(jp.RAIL, _verdicts(8, 300), 0.05, _calibrated(labeller="delegate"))
    assert result.passed
    lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert lines and all("delegate-anchored" in line for line in lines)

    jp.scored_run(jp.RAIL, _verdicts(8, 300), 0.05, _calibrated(labeller="owner"))
    assert "delegate-anchored" not in capsys.readouterr().out

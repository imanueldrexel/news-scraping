"""OPS-59 (#526): the event_pair task's failing label `undecided` is no anchor's label, so OPS-55's recall term
must count the anchors labelled `different` (calling two events `same` is the error that matters). Anchors and
verdicts are built by hand; the panel is not called."""
import pytest

from newscrawler.core import judge_panel as jp

TASK = jp.EVENT_PAIR


def _anchors():
    return ([jp.Anchor(f"s{i}", "same", "constructed") for i in range(30)]
            + [jp.Anchor(f"d{i}", "different", "constructed") for i in range(30)])


def _as_labelled(anchors):
    return {a.item_id: jp.Verdict(a.label, "") for a in anchors}


def test_ac1_a_perfect_panel_on_same_and_different_anchors_calibrates(capsys):
    anchors = _anchors()
    calibration = jp.calibrate(TASK, _as_labelled(anchors), anchors)
    assert (calibration.agreement, calibration.kappa) == (1.0, 1.0)
    assert (calibration.failing_found, calibration.failing_n) == (30, 30)
    assert jp.calibrated(calibration, TASK)
    assert "different found 30 of 30, recall 1.000" in jp.calibration_text(TASK, calibration)
    jp.report_calibration(TASK, _as_labelled(anchors), anchors)
    out = capsys.readouterr().out
    assert "different found 30 of 30" in out and ": calibrated" in out, out


def test_ac2_eight_different_anchors_missed_gives_22_of_30_and_uncalibrated(capsys):
    anchors = _anchors()
    verdicts = _as_labelled(anchors)
    for i in range(8):
        verdicts[f"d{i}"] = jp.Verdict("undecided" if i % 2 else "same", "")
    calibration = jp.calibrate(TASK, verdicts, anchors)
    assert (calibration.failing_found, calibration.failing_n) == (22, 30)
    assert round(calibration.recall, 3) == 0.733
    assert not jp.calibrated(calibration, TASK)
    assert "different found 22 of 30, recall 0.733" in jp.calibration_text(TASK, calibration)
    jp.report_calibration(TASK, verdicts, anchors)
    out = capsys.readouterr().out
    assert "different found 22 of 30" in out and "uncalibrated" in out, out


@pytest.mark.parametrize("task", [jp.RAIL, jp.MERGE, jp.MOMENT, jp.MOMENT_LABEL], ids=lambda t: t.name)
def test_ac3_other_tasks_still_count_their_failing_label(task):
    passing = next(lab for lab in task.labels if lab != task.failing)
    anchors = ([jp.Anchor(f"f{i}", task.failing, "owner") for i in range(20)]
               + [jp.Anchor(f"p{i}", passing, "owner") for i in range(20)])
    verdicts = {a.item_id: jp.Verdict(a.label, "") for a in anchors}
    for i in range(5):
        verdicts[f"f{i}"] = jp.Verdict(passing, "")
    calibration = jp.calibrate(task, verdicts, anchors)
    assert (calibration.failing_found, calibration.failing_n) == (15, 20)
    assert f"{task.failing} found 15 of 20, recall 0.750" in jp.calibration_text(task, calibration)

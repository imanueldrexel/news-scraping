"""OPS-55 (#513, ADR-035 amendment 2026-11-23 night, D5): the calibration gate also needs Cohen's kappa >= 0.60
and >= 3/4 recall on >= 10 failing-label anchors, so a rubber stamp (every verdict the passing label) never
calibrates. Anchors and verdicts are built by hand; the panel is not called."""
from newscrawler.core import judge_panel as jp

TASK = jp.MERGE     # labels correct / wrong; a failure is wrong


def _calibration(failing, found, passing, flagged=0):
    """`failing` anchors labelled wrong, of which the panel finds `found`; `passing` labelled correct, of which the
    panel flags `flagged` as wrong."""
    anchors, verdicts = [], {}
    for i in range(failing):
        anchors.append(jp.Anchor(f"w{i}", "wrong", "owner"))
        verdicts[f"w{i}"] = jp.Verdict("wrong" if i < found else "correct", "")
    for i in range(passing):
        anchors.append(jp.Anchor(f"c{i}", "correct", "owner"))
        verdicts[f"c{i}"] = jp.Verdict("wrong" if i < flagged else "correct", "")
    return jp.calibrate(TASK, verdicts, anchors)


def _verdicts(k, n):
    return [jp.Verdict("wrong" if i < k else "correct", "") for i in range(n)]


def test_ac1_a_rubber_stamp_with_high_agreement_is_uncalibrated(capsys):
    calibration = _calibration(failing=13, found=0, passing=167)     # the 180 merge anchors, always "correct"
    assert calibration.agreement >= 0.90
    assert jp.scored_run(TASK, _verdicts(0, 300), 0.05, calibration) == "uncalibrated"
    out = capsys.readouterr().out
    assert "uncalibrated" in out and "PASS" not in out
    assert "agreement 0.928" in out, out
    assert "kappa 0.000" in out, out
    assert "recall 0.000" in out, out


def test_ac2_kappa_above_the_floor_but_seven_of_thirteen_found_is_uncalibrated(capsys):
    calibration = _calibration(failing=13, found=7, passing=167)     # no false flags: kappa 0.68 (ticket)
    assert calibration.agreement >= 0.90 and calibration.kappa >= 0.60
    assert jp.scored_run(TASK, _verdicts(0, 300), 0.05, calibration) == "uncalibrated"
    out = capsys.readouterr().out
    assert "uncalibrated" in out and "PASS" not in out
    assert "7 of 13" in out, out
    assert "recall 0.538" in out, out


def test_ac2_fewer_than_ten_failing_label_anchors_is_uncalibrated(capsys):
    calibration = _calibration(failing=9, found=9, passing=60)       # perfect panel, too few failing anchors
    assert calibration.agreement >= 0.90 and calibration.kappa >= 0.60
    assert jp.scored_run(TASK, _verdicts(0, 300), 0.05, calibration) == "uncalibrated"
    out = capsys.readouterr().out
    assert "uncalibrated" in out and "PASS" not in out
    assert "9 of 9" in out, out
    assert "recall 1.000" in out, out


def test_ac3_a_calibrated_panel_scores_at_the_wilson_bound_and_prints_agreement_kappa_recall(capsys):
    calibration = _calibration(failing=13, found=10, passing=167, flagged=2)
    assert calibration.agreement >= 0.90 and calibration.kappa >= 0.60
    result = jp.scored_run(TASK, _verdicts(8, 300), 0.05, calibration)
    assert result != "uncalibrated"
    assert (result.k, result.n, result.passed) == (8, 300, True)
    assert result.bound == jp.wilson_upper(8, 300)
    lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert lines and all("PASS" in line or "FAIL" in line for line in lines), lines
    for line in lines:
        assert f"agreement {calibration.agreement:.3f}" in line, line
        assert f"kappa {calibration.kappa:.3f}" in line, line
        assert "recall 0.769" in line, line


def test_ac3_a_calibrated_panel_is_what_calibrated_reports():
    assert jp.calibrated(_calibration(failing=13, found=10, passing=167, flagged=2))
    assert not jp.calibrated(_calibration(failing=13, found=0, passing=167))
    assert not jp.calibrated(_calibration(failing=13, found=7, passing=167))
    assert not jp.calibrated(_calibration(failing=9, found=9, passing=60))

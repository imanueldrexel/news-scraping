"""QA of SYS-213 (#479) round 1, AC3 (live): the backtest command must write a report. Read-only on the
production DB and the price lake; on success it writes reports/group_divergence_backtest_<as_of>.md."""
import glob
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


def test_control_ksei_rows_are_loaded():
    out = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "experiments", "backtest_group_divergence.py")],
                         cwd=ROOT, capture_output=True, text=True)
    assert "no KSEI rows" not in out.stdout


def test_ac3_backtest_writes_a_report():
    before = set(glob.glob(os.path.join(ROOT, "reports", "group_divergence_backtest_*.md")))
    out = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "experiments", "backtest_group_divergence.py")],
                         cwd=ROOT, capture_output=True, text=True)
    assert out.returncode == 0, out.stdout.strip().splitlines()[-1:]
    written = set(glob.glob(os.path.join(ROOT, "reports", "group_divergence_backtest_*.md")))
    assert written, "no report file"
    text = open(sorted(written - before or written)[-1], encoding="utf-8").read()
    for needle in ("Trigger events", "Statistic", "Bootstrap p", "Direction accuracy", "| year |", "## Caveats"):
        assert needle in text, needle

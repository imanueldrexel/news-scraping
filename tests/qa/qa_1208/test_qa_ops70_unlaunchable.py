"""QA of OPS-70 (#619), round 1: a Verify whose command cannot be launched must not read green.

AC1: "the exit code is B's code when A passes and A's when A fails, the same as in PowerShell".
PowerShell exits 1 when A (or B) is not found; run_verify's `exit $LASTEXITCODE` exits 0,
because $LASTEXITCODE is never set (or still holds A's 0).
"""
import importlib.util
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location("ticket_qa_ops70", ROOT / "scripts" / "ticket.py")
ticket = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ticket)

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Verify lines are PowerShell (Windows)")
PY = r"venv\Scripts\python.exe"
MISSING = r"venv\Scripts\no_such_tool.exe"


@pytest.fixture
def root(tmp_path):
    subprocess.run(["cmd", "/c", "mklink", "/J", str(tmp_path / "venv"), str(ROOT / "venv")],
                   check=True, capture_output=True)
    (tmp_path / "tickets").mkdir()
    yield tmp_path
    subprocess.run(["cmd", "/c", "rmdir", str(tmp_path / "venv")], capture_output=True)


def _run_verify(root, cmd):
    (root / "tickets" / "XYZ-1.md").write_text(
        f"# XYZ-1 (#1): t\n\nStatus: in-dev\n\n## Verify\n`{cmd}`\n\n## Out of scope\n- n\n", encoding="utf-8")
    return ticket.run_verify("XYZ-1", root=root, capture=True)


def _powershell_rc(root, cmd):
    shell = shutil.which("pwsh") or "powershell"
    return subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command", cmd],
                          cwd=root, capture_output=True).returncode


def test_control_a_fails_with_its_own_code(root):
    rc, out = _run_verify(root, f'{PY} -c "raise SystemExit(2)"; if ($?) {{ {PY} -c "raise SystemExit(0)" }}')
    assert rc == 2, out[:300]


@pytest.mark.parametrize("cmd", [
    f'{MISSING} -q; if ($?) {{ {PY} -c "raise SystemExit(0)" }}',   # A fails (not found)
    f'{PY} -c "raise SystemExit(0)"; if ($?) {{ {MISSING} -q }}',   # A passes, B fails (not found)
], ids=["A not found", "A passes, B not found"])
def test_unlaunchable_command_reads_red_as_in_powershell(root, cmd):
    rc, out = _run_verify(root, cmd)
    ps = _powershell_rc(root, cmd)
    assert ps != 0  # PowerShell itself reports the failure
    assert rc not in (0, None), f"run_verify rc={rc} (green), PowerShell rc={ps}: {out[:300]}"

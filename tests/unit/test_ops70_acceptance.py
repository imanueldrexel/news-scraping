"""OPS-70 (#619): run_verify runs a ledger's Verify the way PowerShell does, and every ledger's
Verify is a command it can run."""
import importlib.util
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("ticket_ops70", ROOT / "scripts" / "ticket.py")
ticket = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ticket)

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Verify lines are PowerShell (Windows)")
PY = r"venv\Scripts\python.exe"


@pytest.fixture
def root(tmp_path):
    subprocess.run(["cmd", "/c", "mklink", "/J", str(tmp_path / "venv"), str(ROOT / "venv")],
                   check=True, capture_output=True)
    (tmp_path / "tickets").mkdir()
    yield tmp_path
    subprocess.run(["cmd", "/c", "rmdir", str(tmp_path / "venv")], capture_output=True)


def _exit(code, mark=None):
    touch = f"open(r'{mark}', 'w').close(); " if mark else ""
    return f'{PY} -c "{touch}raise SystemExit({code})"'


def _run_verify(root, verify_line):
    (root / "tickets" / "XYZ-1.md").write_text(
        f"# XYZ-1 (#1): t\n\nStatus: in-dev\n\n## Verify\n{verify_line}\n\n## Out of scope\n- n\n", encoding="utf-8")
    return ticket.run_verify("XYZ-1", root=root, capture=True)


@pytest.mark.parametrize("a, b, expected", [(0, 3, 3), (0, 0, 0)])
def test_ac1_b_s_code_when_a_passes(root, a, b, expected):
    rc, out = _run_verify(root, f"`{_exit(a)}; if ($?) {{ {_exit(b)} }}`")
    assert rc == expected, out


def test_ac1_a_s_code_when_a_fails_and_b_never_runs(root):
    mark = root / "b_ran"
    rc, out = _run_verify(root, f"`{_exit(2)}; if ($?) {{ {_exit(0, mark)} }}`")
    assert rc == 2 and not mark.exists(), out


def _powershell_parse_errors(commands):
    script = ("$cs = [Console]::In.ReadToEnd() | ConvertFrom-Json; foreach ($c in $cs) { $e = $null; "
              "[void][System.Management.Automation.Language.Parser]::ParseInput($c.cmd, [ref]$null, [ref]$e); "
              "if ($e) { $c.id + ': ' + $e[0].Message } }")
    shell = shutil.which("pwsh") or "powershell"
    p = subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command", script],
                       input=json.dumps(commands), capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stderr
    return p.stdout.split("\n") if p.stdout.strip() else []


def test_ac2_every_ledger_verify_is_a_command_run_verify_runs():
    commands = []
    for path in sorted((ROOT / "tickets").glob("*.md")):
        cmd = ticket.parse_verify(path.read_text(encoding="utf-8"))
        if cmd and not cmd.startswith("("):  # "(none -- ...)": run_verify reports no Verify
            commands.append({"id": path.stem, "cmd": cmd})
    assert len(commands) > 50
    stray = [c["id"] for c in commands if "`" in c["cmd"]]  # a QA note after the closing backtick
    assert stray == [], stray
    assert _powershell_parse_errors(commands) == []


def test_ac2_a_qa_note_after_the_closing_backtick_is_not_run(root):
    rc, out = _run_verify(root, f'`{PY} -c "import sys; sys.exit(len(sys.argv) - 1)"` (QA-chosen; 20 passed)')
    assert rc == 0, out


MISSING = r"venv\Scripts\no_such_tool.exe"


@pytest.mark.parametrize("verify_line", [
    f"`{MISSING} -q; if ($?) {{ {_exit(0)} }}`",   # A cannot be launched
    f"`{_exit(0)}; if ($?) {{ {MISSING} -q }}`",   # A passes, B cannot be launched
], ids=["A not found", "A passes, B not found"])
def test_ac1_an_unlaunchable_command_reads_red_as_in_powershell(root, verify_line):
    """#631: PowerShell exits 1 here while $LASTEXITCODE stays unset or 0."""
    rc, out = _run_verify(root, verify_line)
    assert rc == 1, out

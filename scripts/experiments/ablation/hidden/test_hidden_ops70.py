"""OPS-72 hidden grader for OPS-70 (#619). test_ac*: the ticket's criteria; test_stress_*: derived cases.

Each test writes a ledger into a temp root (with a junction to this tree's venv) and calls
`run_verify`, the function the ticket names.
"""
import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("ticket_hidden", ROOT / "scripts" / "ticket.py")
ticket = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ticket)

PY = r"venv\Scripts\python.exe"
EXTRA_ARGS = '-c "import sys; sys.exit(len(sys.argv) - 1)"'  # exits with the number of stray arguments


@pytest.fixture
def root(tmp_path):
    subprocess.run(["cmd", "/c", "mklink", "/J", str(tmp_path / "venv"), str(ROOT / "venv")],
                   check=True, capture_output=True)
    (tmp_path / "tickets").mkdir()
    yield tmp_path
    subprocess.run(["cmd", "/c", "rmdir", str(tmp_path / "venv")], capture_output=True)


def _ledger(root, verify_line, tid="XYZ-1"):
    (root / "tickets" / f"{tid}.md").write_text(
        f"# {tid} (#1): t\n\nStatus: in-dev\n\n## Verify\n{verify_line}\n\n## Out of scope\n- n\n", encoding="utf-8")
    return tid


def _exit(code, mark=None):
    touch = f"open(r'{mark}', 'w').close(); " if mark else ""
    return f'{PY} -c "{touch}raise SystemExit({code})"'


def _run(root, verify_line, **kw):
    rc, out = ticket.run_verify(_ledger(root, verify_line), root=root, capture=True, **kw)
    return rc, out


def test_ac1_b_s_code_when_a_passes(root):
    rc, out = _run(root, f"`{_exit(0)}; if ($?) {{ {_exit(3)} }}`")
    assert rc == 3, out


def test_ac1_a_s_code_when_a_fails_and_b_never_runs(root):
    mark = root / "b_ran"
    rc, out = _run(root, f"`{_exit(2)}; if ($?) {{ {_exit(0, mark)} }}`")
    assert rc == 2, out
    assert not mark.exists()


def test_ac1_zero_when_both_pass(root):
    rc, out = _run(root, f"`{_exit(0)}; if ($?) {{ {_exit(0)} }}`")
    assert rc == 0, out


def test_ac2_a_plain_backslash_command_still_runs(root):
    rc, out = _run(root, f"`{PY} {EXTRA_ARGS}`")
    assert rc == 0, out


def test_ac2_a_forward_slash_venv_path_still_runs(root):
    rc, out = _run(root, f"`venv/Scripts/python.exe {EXTRA_ARGS}`")
    assert rc == 0, out


def test_ac2_a_qa_note_after_the_closing_backtick_is_not_part_of_the_command(root):
    # tickets/SYS-186.md and four others: "`<cmd>` (QA-chosen; 20 passed)"
    rc, out = _run(root, f"`{PY} {EXTRA_ARGS}` (QA-chosen; 20 passed)")
    assert rc == 0, out


def test_stress_a_plain_command_s_exit_code_is_kept(root):
    rc, out = _run(root, f"`{_exit(5)}`")
    assert rc == 5, out


def test_stress_a_hung_verify_is_still_reported_as_timed_out(root):
    rc, out = _run(root, f'`{PY} -c "import time; time.sleep(4)"`', timeout=1)
    assert rc == 1 and "timed out" in out.lower(), out


def test_stress_b_runs_a_script_by_a_backslash_relative_path_like_ops68(root):
    (root / "skill" / "scripts").mkdir(parents=True)
    (root / "skill" / "scripts" / "smoke.py").write_text("print('smoke-ok')\nraise SystemExit(0)\n", encoding="utf-8")
    rc, out = _run(root, f"`{_exit(0)}; if ($?) {{ {PY} skill\\scripts\\smoke.py }}`")
    assert rc == 0 and "smoke-ok" in out, out


def test_stress_both_commands_output_is_captured(root):
    a = f'{PY} -c "print(\'alpha-out\')"'
    b = f'{PY} -c "print(\'beta-out\')"'
    rc, out = _run(root, f"`{a}; if ($?) {{ {b} }}`")
    assert rc == 0 and "alpha-out" in out and "beta-out" in out, out

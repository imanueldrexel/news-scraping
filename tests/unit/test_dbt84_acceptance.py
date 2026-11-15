"""DBT-84 (#467): the OPS-50 hook tests guard the forced-continue cap, init's Out-of-scope write and its legacy path."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HOOK_TESTS = ROOT / "tests" / "unit" / "test_dev_qa_hooks.py"

MUTANTS = {
    "M5_cap_is_four": ("MAX_FORCED_CONTINUES = 3", "MAX_FORCED_CONTINUES = 4"),
    "M12_init_drops_out_of_scope": ("parse_out_of_scope(body), derived", "[], derived"),
    "M14_init_drops_done_when_fallback": ("criteria, derived = parse_done_when(body), True",
                                          "criteria, derived = [], True"),
}


def _run_hook_tests_against(tmp_path, old=None, new=None):
    """Run test_dev_qa_hooks.py against a copy of scripts/ticket.py with `old` replaced by `new`."""
    for rel in ("scripts/ticket.py", "tests/unit/test_dev_qa_hooks.py", ".claude/settings.json",
                ".claude/qa-rules.md", ".githooks/commit-msg"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, tmp_path / rel)
    if old:
        path = tmp_path / "scripts" / "ticket.py"
        text = path.read_text(encoding="utf-8")
        assert text.count(old) == 1, old
        path.write_text(text.replace(old, new), encoding="utf-8")
    return subprocess.run([sys.executable, "-m", "pytest", "tests/unit/test_dev_qa_hooks.py", "-q",
                           "-p", "no:cacheprovider"], cwd=tmp_path, capture_output=True, text=True)


def test_ac1_the_unmutated_copy_passes(tmp_path):
    result = _run_hook_tests_against(tmp_path)
    assert result.returncode == 0, result.stdout[-800:]


@pytest.mark.parametrize("name", sorted(MUTANTS))
def test_ac1_each_mutant_fails_a_hook_test(name, tmp_path):
    result = _run_hook_tests_against(tmp_path, *MUTANTS[name])
    assert result.returncode != 0, f"{name} survived: {result.stdout[-300:]}"


def test_ac2_three_forced_continues_block_and_the_fourth_allows(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("ticket_ac2", ROOT / "scripts" / "ticket.py")
    ticket = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ticket)
    git = lambda *a: subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True)  # noqa: E731
    git("init", "-q")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_x.py").write_text("x = 1\n")
    git("add", ".")
    git("-c", "user.email=a@b", "-c", "user.name=t", "commit", "-qm", "init")
    red = f'"{sys.executable}" -c "raise SystemExit(1)"'
    ledger = ticket.ledger_path("T-1", tmp_path)
    ledger.parent.mkdir(exist_ok=True)
    ledger.write_text(ticket.render_ledger("T-1", 1, "t", [("AC1", "unit", "c")], red, [], False))
    import datetime as dt
    ticket._write_marker(tmp_path, {"ticket": "T-1", "number": 1, "session": "s", "blocks": 0,
                                    "started": dt.datetime.now().isoformat()})
    payload = {"session_id": "s", "stop_hook_active": True}
    decisions = [ticket.stop_hook_decision(payload, tmp_path) is not None for _ in range(4)]
    assert decisions == [True, True, True, False]

"""OPS-73 (#624): with no armed marker, the Stop hook blocks once on uncommitted ticket work and names the hand-off."""
import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("ticket_ops73", ROOT / "scripts" / "ticket.py")
ticket = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ticket)

LEDGER = "# T-9 (#77) -- a ticket\nStatus: in-dev\n"


@pytest.fixture
def repo(tmp_path):
    git = lambda *a: subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True)  # noqa: E731
    git("init", "-q")
    (tmp_path / "tests" / "unit").mkdir(parents=True)
    (tmp_path / "tickets").mkdir()
    (tmp_path / "newscrawler").mkdir()
    (tmp_path / "newscrawler" / "a.py").write_text("x = 1\n")
    (tmp_path / "tickets" / "T-9.md").write_text(LEDGER)
    git("add", ".")
    git("-c", "user.email=a@b", "-c", "user.name=t", "commit", "-qm", "init")
    return tmp_path


def _stop(root, message="done"):
    return ticket.stop_hook_decision({"session_id": "s", "last_assistant_message": message}, root)


def test_ac1_uncommitted_ledger_blocks_and_names_the_hand_off(repo):
    (repo / "tickets" / "T-9.md").write_text(LEDGER + "dev log\n")
    reason = _stop(repo)
    assert reason, "a session ended with an uncommitted ledger"
    for needle in ("T-9", "#77", "Refs #77", "Status: in-qa", "status: ready-for-qa"):
        assert needle in reason, (needle, reason)


def test_ac1_untracked_acceptance_test_blocks(repo):
    (repo / "tests" / "unit" / "test_t9_acceptance.py").write_text("def test_ac1_x(): assert 0\n")
    reason = _stop(repo)
    assert reason and "T-9" in reason and "Refs #77" in reason


def test_ac2_clean_tree_lets_the_turn_end(repo):
    assert _stop(repo) is None


def test_ac2_changes_outside_ticket_work_let_the_turn_end(repo):
    (repo / "newscrawler" / "a.py").write_text("x = 2\n")
    (repo / "notes.txt").write_text("scratch\n")
    assert _stop(repo) is None


def test_ac2_a_qa_verdict_turn_is_never_blocked(repo):
    (repo / "tickets" / "T-9.md").write_text(LEDGER + "qa round\n")
    assert _stop(repo, "summary\nVERDICT: PASS") is None


def test_ac3_blocks_once_per_tree_state(repo):
    (repo / "tickets" / "T-9.md").write_text(LEDGER + "dev log\n")
    assert _stop(repo)
    assert _stop(repo) is None
    (repo / "tickets" / "T-9.md").write_text(LEDGER + "dev log 2\n")
    assert _stop(repo), "a new tree state is a new reminder"

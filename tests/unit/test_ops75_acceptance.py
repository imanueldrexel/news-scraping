"""OPS-75 (#627): a poteto-mode prompt that names no ticket gets a write-ticket-first reminder."""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("ticket_ops75", ROOT / "scripts" / "ticket.py")
ticket = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ticket)


def test_ac1_poteto_prompt_without_ticket_gets_the_reminder():
    text = ticket.prompt_hook_context("/pstack:poteto-mode fix the duplicate chips on /entitas")
    assert text and "write-ticket" in text and "ticket.py next-id" in text, text


@pytest.mark.parametrize("prompt", [
    "/pstack:poteto-mode work SYS-288 until Verify is green",
    "/pstack:poteto-mode take over #611",
    "fix the duplicate chips on /entitas",
    "/qa-issue OPS-75",
])
def test_ac2_named_ticket_or_other_prompt_gets_nothing(prompt):
    assert ticket.prompt_hook_context(prompt) is None


def _run(stdin):
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "ticket.py"), "prompt-hook"],
                          input=stdin, capture_output=True, text=True, timeout=60)


def test_ac3_cli_prints_additional_context_and_is_registered():
    out = _run(json.dumps({"hook_event_name": "UserPromptSubmit", "prompt": "/pstack:poteto-mode add X"}))
    assert out.returncode == 0, out.stderr
    spec = json.loads(out.stdout)["hookSpecificOutput"]
    assert spec["hookEventName"] == "UserPromptSubmit" and "write-ticket" in spec["additionalContext"]
    bad = _run("not json")
    assert bad.returncode == 0 and bad.stdout.strip() == ""
    settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    commands = [h["command"] for e in settings["hooks"]["UserPromptSubmit"] for h in e["hooks"]]
    assert any("ticket.py" in c and "prompt-hook" in c for c in commands), commands

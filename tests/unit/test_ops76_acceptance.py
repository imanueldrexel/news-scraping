"""OPS-76 (#628): only the repo's ticket IDs count as a named ticket; UTF-8 / SHA-256 do not."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("ticket_ops76", ROOT / "scripts" / "ticket.py")
ticket = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ticket)


@pytest.mark.parametrize("prompt", [
    "/pstack:poteto-mode fix UTF-8 decoding in the detik scraper",
    "/pstack:poteto-mode add SHA-256 hashes to the cache",
])
def test_ac1_hyphenated_non_ticket_token_still_gets_the_reminder(prompt):
    text = ticket.prompt_hook_context(prompt)
    assert text and "write-ticket" in text, text


@pytest.mark.parametrize("named", ["SYS-288", "SRC-03", "OPS-75", "DBT-91", "#611"])
def test_ac2_named_ticket_gets_nothing(named):
    assert ticket.prompt_hook_context(f"/pstack:poteto-mode work {named} until Verify is green") is None

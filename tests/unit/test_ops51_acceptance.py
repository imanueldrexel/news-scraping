"""OPS-51 (#470): ticket.py reads a bare '**Done when:**' line followed by '- [ ]' items."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("ticket", ROOT / "scripts" / "ticket.py")
ticket = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ticket)

BARE = """**Where:** `source_check.py`

**Symptom:** something.

**Done when:**
- [ ] both probes are refused
- [ ] QA's cases are unchanged
  - nested detail
- [x] `tests/unit` green
"""

HEADING = "## Done when\n- [ ] one\n- [ ] two\n"
FIELD = "- **Done when:** one\n- **Out of scope:** nothing\n"


def test_ac1_bare_done_when_gives_one_criterion_per_top_level_item():
    assert ticket.parse_done_when(BARE) == [
        ("AC1", "?", "both probes are refused"),
        ("AC2", "?", "QA's cases are unchanged; nested detail"),
        ("AC3", "?", "`tests/unit` green"),
    ]


def test_ac2_init_writes_the_bare_done_when_criteria(tmp_path, monkeypatch):
    monkeypatch.setattr(ticket, "ROOT", tmp_path)
    monkeypatch.setattr(ticket, "resolve", lambda ref: (9, "SYS-9"))
    monkeypatch.setattr(ticket, "_gh_json", lambda args: {"title": "[SYS-9] t", "body": BARE})
    assert ticket.init("SYS-9") == 0
    text = (tmp_path / "tickets" / "SYS-9.md").read_text(encoding="utf-8")
    assert "| AC1 | ? | both probes are refused |" in text and "| AC3 |" in text


def test_ac3_heading_and_field_forms_are_unchanged():
    assert ticket.parse_done_when(HEADING) == [("AC1", "?", "one"), ("AC2", "?", "two")]
    assert ticket.parse_done_when(FIELD) == [("AC1", "?", "one")]

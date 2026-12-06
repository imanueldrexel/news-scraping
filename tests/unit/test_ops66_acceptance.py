"""OPS-66: a `status: qa-held` label so HELD tickets stop counting against dev's ready-for-qa cap."""
import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("ticket", ROOT / "scripts" / "ticket.py")
ticket = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ticket)

READY, HELD, FAILED = "status: ready-for-qa", "status: qa-held", "status: qa-failed"


def _fake_gh(issues, view=None):
    """A gh stand-in: `issue list` honours every --label filter; `issue view` returns `view`."""

    def gh(args):
        if args[:2] == ["issue", "list"]:
            wanted = [args[i + 1] for i, a in enumerate(args) if a == "--label"]
            return [
                dict(i, labels=[{"name": n} for n in i["labels"]])
                for i in issues
                if all(w in i["labels"] for w in wanted)
            ]
        return view

    return gh


def _ledger(root, tid, number, extra=""):
    d = root / "tickets"
    d.mkdir(exist_ok=True)
    (d / f"{tid}.md").write_text(
        f"# {tid} (#{number}) -- t\nStatus: in-qa (HELD AC3)\nRound: 1 / 3\n{extra}\n## Verify\n`x`\n",
        encoding="utf-8",
    )


def test_ac1_show_splits_the_queue_into_awaiting_review_and_held(tmp_path, monkeypatch, capsys):
    issues = [{"number": n, "title": f"[SYS-{n}] t", "labels": [READY]} for n in range(1, 4)]
    issues += [{"number": n, "title": f"[SYS-{n}] t", "labels": [READY, HELD]} for n in range(4, 8)]
    view = {"number": 1, "title": "[SYS-1] t", "state": "OPEN", "labels": [], "body": "b", "comments": []}
    monkeypatch.setattr(ticket, "ROOT", tmp_path)
    monkeypatch.setattr(ticket, "resolve", lambda ref: (1, "SYS-1"))
    monkeypatch.setattr(ticket, "_gh_json", _fake_gh(issues, view))
    assert ticket.show("SYS-1") == 0
    lines = [l for l in capsys.readouterr().out.splitlines() if l.startswith("ready-for-qa queue:")]
    assert lines == ["ready-for-qa queue: 7 (awaiting review 3, held 4)"]

    skill = (ROOT / ".claude" / "skills" / "implement-issue" / "SKILL.md").read_text(encoding="utf-8")
    step1 = next(l for l in skill.splitlines() if l.startswith("1. **Queue check.**"))
    assert re.search(r"awaiting review.*≥ 6", step1), step1


def test_ac2_held_lists_due_and_undated_tickets_and_omits_future_ones(tmp_path, monkeypatch, capsys):
    issues = [
        {"number": 595, "title": "[OPS-65] a", "labels": [READY, HELD]},
        {"number": 553, "title": "[SYS-263] b", "labels": [READY, HELD]},
        {"number": 312, "title": "[SYS-135] c", "labels": [READY, HELD]},
    ]
    _ledger(tmp_path, "OPS-65", 595, "Held until: 2026-12-08 (AC3: the 12-07/12-08 crawl_memory rows)\n")
    _ledger(tmp_path, "SYS-263", 553, "Held until: 2026-12-13 (AC5: the Sunday monitor run)\n")
    _ledger(tmp_path, "SYS-135", 312)
    monkeypatch.setattr(ticket, "ROOT", tmp_path)
    monkeypatch.setattr(ticket, "_gh_json", _fake_gh(issues))
    assert ticket.main(["held", "--today", "2026-12-09"]) == 0
    out = capsys.readouterr().out
    first = [l for l in out.splitlines() if "OPS-65" in l]
    third = [l for l in out.splitlines() if "SYS-135" in l]
    assert len(first) == 1 and "due" in first[0], out
    assert len(third) == 1 and "no date" in third[0], out
    assert "SYS-263" not in out, out


def _row(text, verdict):
    return next(l for l in text.splitlines() if l.startswith(f"| {verdict} |"))


def test_ac3_qa_rules_and_skill_move_the_held_label():
    rules = (ROOT / ".claude" / "qa-rules.md").read_text(encoding="utf-8")
    held = _row(rules, "HELD")
    assert f"add `{HELD}`" in held and "`Held until:`" in held, held
    passed = _row(rules, "PASS")
    assert f"`{READY}`" in passed and f"`{HELD}`" in passed and "remove" in passed, passed
    blocked = _row(rules, "BLOCKED")
    assert f"`{READY}`" in blocked and f"`{HELD}`" in blocked and f"add `{FAILED}`" in blocked, blocked

    skill = (ROOT / ".claude" / "skills" / "qa-issue" / "SKILL.md").read_text(encoding="utf-8")
    step1 = skill.split("1. **Preconditions.**", 1)[1].split("2. **Round.**", 1)[0]
    assert "ticket.py held" in step1, step1

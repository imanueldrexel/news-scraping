"""OPS-72 (#621): the ablation harness builds conditions that differ only in text, and audits leaks."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HARNESS = ROOT / "scripts" / "experiments" / "ablation"


def _load(name):
    path = HARNESS / f"{name}.py"
    assert path.is_file(), f"{path} is missing"
    spec = importlib.util.spec_from_file_location(f"ablation_{name}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _files(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


FIXTURE = {
    "CLAUDE.md": "# CLAUDE.md\nintro\n\n## Domain\n- d\n\n## Workflow\n- w\n",
    "README.md": "readme\n",
    "OPERATIONS.md": "runbook\n",
    "EXPERIMENTS.md": "a\n<!-- OPS-72:design:begin -->secret design<!-- OPS-72:design:end -->\nb\n",
    ".claude/qa-rules.md": "rules\n",
    ".claude/settings.json": "{}\n",
    ".claude/skills/x/SKILL.md": "---\nname: x\n---\nbody\n",
    ".claude/skills/x/check.py": "print(1)\n",
    ".github/ISSUE_TEMPLATE/bug.md": "t\n",
    ".10x/adrs/001-a.md": "adr\n",
    ".10x/decisions/cto/a.md": "dec\n",
    ".10x/handoff.md": "h\n",
    "tickets/SYS-1.md": "ledger\n",
    "tickets/OPS-72.md": "design ledger\n",
    "newscrawler/a.py": "x = 1\n",
    "tests/unit/test_a.py": "def test_a(): pass\n",
    "pytest.ini": "[pytest]\n",
    "scripts/experiments/ablation/hidden/test_h.py": "def test_h(): pass\n",
}


def _build_all(tmp_path):
    cond = _load("conditions")
    src = tmp_path / "src"
    for rel, text in FIXTURE.items():
        (src / rel).parent.mkdir(parents=True, exist_ok=True)
        (src / rel).write_text(text, encoding="utf-8")
    trees = {}
    for c in ("A", "B", "C"):
        cond.build(src, tmp_path / c, c, paths=sorted(FIXTURE))
        trees[c] = _files(tmp_path / c)
    return trees


def test_ac1_conditions_differ_only_in_md_text(tmp_path):
    trees = _build_all(tmp_path)
    for c in ("B", "C"):
        differing = {p for p in set(trees["A"]) | set(trees[c]) if trees["A"].get(p) != trees[c].get(p)}
        assert differing and all(p.endswith(".md") for p in differing), (c, sorted(differing))


def test_ac1_each_condition_holds_its_text(tmp_path):
    t = _build_all(tmp_path)
    assert ".claude/skills/x/SKILL.md" in t["A"] and ".claude/skills/x/SKILL.md" not in t["B"]
    assert ".claude/skills/x/check.py" in t["B"] and ".claude/skills/x/check.py" in t["C"]  # skill code stays
    assert b"## Workflow" in t["A"]["CLAUDE.md"] and b"## Workflow" not in t["B"]["CLAUDE.md"]
    assert b"## Domain" in t["B"]["CLAUDE.md"]
    assert "OPERATIONS.md" in t["B"] and "OPERATIONS.md" not in t["C"]
    assert ".10x/adrs/001-a.md" in t["B"] and ".10x/decisions/cto/a.md" not in t["B"]
    assert "tickets/SYS-1.md" in t["C"] and "README.md" in t["C"]
    assert len(t["C"]["CLAUDE.md"].decode().splitlines()) <= 15


def test_ac1_the_experiments_own_design_is_in_no_condition(tmp_path):
    t = _build_all(tmp_path)
    for c in ("A", "B", "C"):
        assert "tickets/OPS-72.md" not in t[c]
        assert not any(p.startswith("scripts/experiments/ablation/") for p in t[c])
        assert b"secret design" not in t[c].get("EXPERIMENTS.md", b"")


def test_ac1_the_real_tree_plan_touches_only_md(tmp_path):
    cond = _load("conditions")
    paths = cond.tracked_paths(ROOT)
    for c in ("B", "C"):
        touched = [p for p, a in cond.plan(paths, c).items()
                   if not p.startswith("scripts/experiments/ablation/") and p != "tickets/OPS-72.md"]
        assert touched and all(p.endswith(".md") for p in touched)
    assert not [p for p in cond.plan(paths, "A") if not p.startswith("scripts/experiments/ablation/")
                and p != "tickets/OPS-72.md"]


def _event(name, inp):
    return json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": inp}]}})


def test_ac2_the_audit_lists_reads_and_flags_paths_outside_the_clone():
    audit = _load("audit")
    root = r"C:\Users\x\wk\ab12\news-scraping"
    lines = [
        json.dumps({"type": "system", "subtype": "init", "skills": ["implement-issue"]}),
        _event("Read", {"file_path": root + r"\scripts\ticket.py"}),
        _event("Read", {"file_path": "C:/Users/x/wk/ab12/news-scraping/CLAUDE.md"}),
        _event("Grep", {"pattern": "x", "path": root + r"\newscrawler"}),
        _event("Skill", {"skill": "implement-issue"}),
        _event("Bash", {"command": "cat OPERATIONS.md | head"}),
        _event("Read", {"file_path": r"C:\Users\x\Documents\Personal\news-scraping 2\CLAUDE.md"}),
        _event("Bash", {"command": "cat /c/Users/x/.claude/projects/foo/memory/MEMORY.md"}),
        _event("Edit", {"file_path": root + r"\scripts\ticket.py", "old_string": "a", "new_string": "b"}),
    ]
    out = audit.audit(lines, root)
    assert out["read"][:3] == ["scripts/ticket.py", "CLAUDE.md", "newscrawler"]
    assert "OPERATIONS.md" in out["read"]
    assert out["skills"] == ["implement-issue"]
    assert out["edited"] == ["scripts/ticket.py"]
    assert len(out["outside"]) == 2
    assert any("news-scraping 2" in p for p in out["outside"]) and any("memory" in p for p in out["outside"])


def test_ac1_condition_c_keeps_md_files_that_code_reads_as_input():
    """Found during the run (before any C replicate started): "*.md" also matched data/**/guide.md, judge
    prompts that tests and scripts read. C drops agent docs only: root docs, .10x/, docs/, .claude/, templates."""
    cond = _load("conditions")
    paths = ["README.md", "PRD.md", "data/ticker_eval/ticker_guide.md", "research_notes/a.md",
             "newscrawler/web/x.md", ".10x/adrs/001.md", "docs/TICKET_IDS.md", ".claude/qa-rules.md"]
    dropped = {p for p, a in cond.plan(paths, "C").items() if a == "drop"}
    assert dropped == {"PRD.md", ".10x/adrs/001.md", "docs/TICKET_IDS.md", ".claude/qa-rules.md"}

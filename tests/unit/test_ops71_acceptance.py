"""OPS-71 (#620): agent rules live in tests and hooks, not CLAUDE.md prose."""
import importlib
import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("ticket_ops71", ROOT / "scripts" / "ticket.py")
ticket = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ticket)


def _rules():
    try:
        return importlib.import_module("newscrawler.tools.repo_rules")
    except ImportError as exc:  # red before the module exists: fail on an assertion, not a collection error
        assert False, f"newscrawler.tools.repo_rules is missing: {exc}"


def _write(root, rel, text):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _clean_tree(root):
    """The smallest tree on which every lint passes."""
    ext = "newscrawler/domain/entities/extraction/"
    _write(root, ext + "website_name.py", 'from enum import Enum\n\nclass WebsiteName(Enum):\n    A = "A"\n')
    _write(root, ext + "url_data.py", 'import enum\n\nclass URL(enum.Enum):\n    A = "https://a/sitemap.xml"\n')
    _write(root, "newscrawler/core/crawler_dict_list.py", "CRAWLER_DICT = {\n    WebsiteName.A.value: ACrawler(),\n}\n")
    _write(root, "newscrawler/core/crawler_url_list.py", "WEB_URL_DICT = {\n    WebsiteName.A.value: URL.A.value,\n}\n")
    _write(root, "newscrawler/domain/services/svc.py", "from newscrawler.domain.entities import x\n")
    _write(root, "scripts/ok.py", "from dotenv import load_dotenv\nload_dotenv()\nfrom newscrawler.core import constants\n")
    _write(root, "__main__.py", "from dotenv import load_dotenv\n\nload_dotenv()\nimport newscrawler\n")


def _run(rules, root):
    return rules.check_all(root, frozen=False)


# ---------------------------------------------------------------- AC1


def test_ac1_clean_fixture_tree_passes(tmp_path):
    rules = _rules()
    _clean_tree(tmp_path)
    assert _run(rules, tmp_path) == []


@pytest.mark.parametrize(
    "rel, text, expect",
    [
        ("scripts/bad.py", "from newscrawler.core import constants\nfrom dotenv import load_dotenv\nload_dotenv()\n",
         "load_dotenv"),
        ("scripts/none.py", "import newscrawler.core.constants\n", "load_dotenv"),
        ("newscrawler/domain/services/leak.py", "from newscrawler.infrastructure.x import Y\n", "layer"),
        ("newscrawler/domain/services/leak2.py", "def f():\n    from newscrawler.application.app import run\n",
         "layer"),
        ("scripts/schema.py", "from dotenv import load_dotenv\nload_dotenv()\nBase.metadata.create_all(engine)\n",
         "create_all"),
        ("newscrawler/tools/idx.py", "vs = FAISS.load_local(path, emb)\n", "load_local"),
    ],
)
def test_ac1_each_planted_violation_is_named(tmp_path, rel, text, expect):
    rules = _rules()
    _clean_tree(tmp_path)
    _write(tmp_path, rel, text)
    found = _run(rules, tmp_path)
    assert len(found) == 1, found
    assert expect in found[0] and Path(rel).name in found[0]


@pytest.mark.parametrize("registry", ["url_data", "crawler_dict_list", "crawler_url_list"])
def test_ac1_a_website_missing_from_a_registry_is_named(tmp_path, registry):
    rules = _rules()
    _clean_tree(tmp_path)
    ext = "newscrawler/domain/entities/extraction/"
    _write(tmp_path, ext + "website_name.py",
           'from enum import Enum\n\nclass WebsiteName(Enum):\n    A = "A"\n    B = "B"\n')
    full = {
        "url_data": (ext + "url_data.py",
                     'import enum\n\nclass URL(enum.Enum):\n    A = "https://a"\n    B = "https://b"\n'),
        "crawler_dict_list": ("newscrawler/core/crawler_dict_list.py",
                              "CRAWLER_DICT = {\n    WebsiteName.A.value: A(),\n    WebsiteName.B.value: B(),\n}\n"),
        "crawler_url_list": ("newscrawler/core/crawler_url_list.py",
                             "WEB_URL_DICT = {\n    WebsiteName.A.value: 1,\n    WebsiteName.B.value: 2,\n}\n"),
    }
    for name, (rel, text) in full.items():
        if name != registry:  # every registry but one knows B
            _write(tmp_path, rel, text)
    found = _run(rules, tmp_path)
    assert len(found) == 1, found
    assert "registry" in found[0] and "B" in found[0]


def test_ac1_heads_tree_passes_with_its_frozen_exceptions():
    rules = _rules()
    assert rules.check_all(ROOT) == []


# ---------------------------------------------------------------- AC2


def test_ac2_a_root_under_claude_worktrees_is_refused(tmp_path):
    rules = _rules()
    root = tmp_path / "repo" / ".claude" / "worktrees" / "agent-x"
    reason = rules.session_refusal(root, str(tmp_path / "repo" / "venv"))
    assert reason and "worktree" in reason


def test_ac2_an_interpreter_outside_a_venv_is_refused(tmp_path):
    rules = _rules()
    reason = rules.session_refusal(tmp_path / "repo", r"C:\Python39")
    assert reason and "venv" in reason


def test_ac2_the_main_root_with_its_venv_is_accepted(tmp_path):
    rules = _rules()
    assert rules.session_refusal(tmp_path / "repo", str(tmp_path / "repo" / "venv")) is None


def test_ac2_the_guard_is_wired_into_the_test_session():
    conftest = (ROOT / "tests" / "conftest.py").read_text(encoding="utf-8")
    assert "session_refusal" in conftest and "pytest_sessionstart" in conftest


# ---------------------------------------------------------------- AC3


@pytest.mark.parametrize(
    "msg",
    ["fix(pipeline): [SYS-1] x", "feat(web): [SYS-2] y\n\nbody only", "test(SYS-1): acceptance tests (red)",
     "qa(SYS-1): round 1 -- PASS", "exp(SYS-3): probe", "docs(ops): runbook"],
)
def test_ac3_a_ticket_commit_without_refs_is_rejected(msg, tmp_path):
    f = tmp_path / "MSG"
    f.write_text(msg, encoding="utf-8")
    assert ticket.check_commit_msg(f) == 1


@pytest.mark.parametrize("msg", ["state(qa): ledgers", "chore(repo): tidy", "fix(pipeline): [SYS-1] x\n\nRefs #12"])
def test_ac3_untyped_or_referenced_commits_pass(msg, tmp_path):
    f = tmp_path / "MSG"
    f.write_text(msg, encoding="utf-8")
    assert ticket.check_commit_msg(f) == 0


def test_ac3_every_ticket_commit_since_ops50_passes(tmp_path):
    out = subprocess.run(
        ["git", "log", "--since=2026-11-14", "--format=%B%x1e"], cwd=ROOT, capture_output=True, check=True
    ).stdout.decode("utf-8", "replace")
    bodies = [b.strip() for b in out.split("\x1e") if b.strip()]
    assert len(bodies) > 100
    f = tmp_path / "MSG"
    rejected = []
    for body in bodies:
        f.write_text(body, encoding="utf-8")
        if ticket.check_commit_msg(f):
            rejected.append(body.splitlines()[0])
    assert rejected == []


# ---------------------------------------------------------------- AC4

GOOD = """- **Motivation:** x

## Acceptance criteria
- AC1 [unit]: Given a, when b, then c.
- AC2 [live: venv\\Scripts\\python.exe scripts/x.py]: Given a, when b, then c.

## Verify
`venv\\Scripts\\python.exe -m pytest tests/unit/test_x_acceptance.py -q`

## Out of scope
- y
"""


def test_ac4_a_well_formed_body_passes():
    assert ticket.lint_body(GOOD) == []


@pytest.mark.parametrize(
    "mutate, expect",
    [
        (lambda b: b.replace("- AC2 [live: venv\\Scripts\\python.exe scripts/x.py]: Given a, when b, then c.\n", ""),
         "2-5"),
        (lambda b: b.replace("## Acceptance criteria\n",
                             "## Acceptance criteria\n" + "".join(f"- AC{k} [unit]: Given a, when b, then c.\n"
                                                                  for k in range(3, 7))),
         "2-5"),
        (lambda b: b.replace("AC1 [unit]", "AC1"), "kind"),
        (lambda b: b.replace("AC1 [unit]", "AC1 [manual]"), "kind"),
        (lambda b: b.split("## Verify")[0] + "## Out of scope\n- y\n", "Verify"),
        (lambda b: b.split("## Out of scope")[0], "Out of scope"),
        (lambda b: b + "\n".join(f"- line {i}" for i in range(40)) + "\n", "40 lines"),
    ],
)
def test_ac4_each_defect_is_named(mutate, expect):
    failures = ticket.lint_body(mutate(GOOD))
    assert failures and any(expect in f for f in failures), failures


@pytest.mark.parametrize("template", ["bug.md", "requirement.md"])
def test_ac4_both_templates_pass_once_filled(template):
    text = (ROOT / ".github" / "ISSUE_TEMPLATE" / template).read_text(encoding="utf-8")
    body = text.split("---", 2)[2]  # drop the front matter
    assert ticket.lint_body(body) == []


def test_ac4_next_id_counts_from_the_highest_title(monkeypatch):
    titles = [{"title": "[OPS-9] a"}, {"title": "[OPS-70] b"}, {"title": "[SYS-300] c"}, {"title": "[OPS-12] d"}]
    monkeypatch.setattr(ticket, "_gh_json", lambda args: titles)
    assert ticket.next_id("OPS") == "OPS-71"


# ---------------------------------------------------------------- AC5


def test_ac5_claude_md_is_under_10000_bytes():
    assert (ROOT / "CLAUDE.md").stat().st_size < 10000


def test_ac5_claude_md_lists_no_migration_file():
    import re

    assert re.findall(r"migrate_\w+\.sql", (ROOT / "CLAUDE.md").read_text(encoding="utf-8")) == []


def test_ac5_every_path_claude_md_names_exists():
    rules = _rules()
    assert rules.doc_path_violations(ROOT / "CLAUDE.md", ROOT) == []


def test_ac5_a_missing_path_is_named(tmp_path):
    rules = _rules()
    _write(tmp_path, "scripts/real.py", "")
    _write(tmp_path, "DOC.md", "Run `scripts/real.py` then `scripts/gone.py`; see `newscrawler/core/x.py:12`.\n")
    found = rules.doc_path_violations(tmp_path / "DOC.md", tmp_path)
    assert found == ["DOC.md names scripts/gone.py, which does not exist",
                     "DOC.md names newscrawler/core/x.py, which does not exist"]

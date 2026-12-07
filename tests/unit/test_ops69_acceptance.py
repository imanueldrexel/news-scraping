"""OPS-69 (#615): the verify-index-queue skill's coverage record points at real code and a real commit."""
import json
import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SKILL_DIR = REPO / ".claude" / "skills" / "verify-index-queue"


def _coverage() -> dict:
    return json.loads((SKILL_DIR / "coverage.json").read_text(encoding="utf-8"))


def test_ac3_every_covered_file_and_function_exists():
    cov = _coverage()
    assert cov["files"], "coverage.json covers no file"
    for rel, names in cov["files"].items():
        path = REPO / rel
        assert path.is_file(), f"covered file {rel} does not exist"
        text = path.read_text(encoding="utf-8")
        for name in names:
            # a Python def/class, or a SQL function/trigger name
            assert re.search(rf"\b{re.escape(name)}\b", text), f"{rel} no longer has {name}"


def test_ac3_sync_commit_is_an_ancestor_of_head():
    sync = _coverage()["sync_commit"]
    assert re.fullmatch(r"[0-9a-f]{40}", sync), f"sync_commit {sync!r} is not a full sha"
    rc = subprocess.run(["git", "merge-base", "--is-ancestor", sync, "HEAD"], cwd=REPO).returncode
    assert rc == 0, f"sync_commit {sync} is not an ancestor of HEAD"


def test_ac3_skill_frontmatter_names_verify_index_queue():
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n", text, re.S)
    assert m and re.search(r"^name:\s*verify-index-queue\s*$", m.group(1), re.M)

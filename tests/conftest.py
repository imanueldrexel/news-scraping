"""OPS-71: refuse a test session from a .claude/worktrees checkout or outside the repo's venv."""
import importlib.util
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("repo_rules", _ROOT / "newscrawler" / "tools" / "repo_rules.py")
_rules = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_rules)


def pytest_sessionstart(session):
    reason = _rules.session_refusal(_ROOT, sys.prefix)
    if reason:
        pytest.exit(reason, returncode=4)

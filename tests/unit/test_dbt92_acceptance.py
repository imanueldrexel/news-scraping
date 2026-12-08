"""DBT-92 (#623): every script that imports newscrawler calls load_dotenv() first, with no exemptions."""
from pathlib import Path

from newscrawler.tools import repo_rules

ROOT = Path(__file__).resolve().parents[2]


def test_ac1_every_script_loads_dotenv_before_newscrawler():
    assert [msg for _, msg in repo_rules.dotenv_violations(ROOT)] == []


def test_ac2_no_script_is_exempt():
    assert repo_rules.FROZEN_DOTENV == set()

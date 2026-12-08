"""DBT-91 (#622): a crawler is registered in WebsiteName, URL and CRAWLER_DICT; WEB_URL_DICT is gone."""
import ast
import subprocess
from pathlib import Path

from newscrawler.tools import repo_rules

ROOT = Path(__file__).resolve().parents[2]
EXT = ROOT / repo_rules.EXTRACTION
DEAD = "WEB_URL_DICT"


def test_ac1_the_three_registries_hold_the_same_names():
    names = repo_rules._enum_members(EXT / "website_name.py", "WebsiteName")
    assert repo_rules._enum_members(EXT / "url_data.py", "URL") == names
    assert repo_rules._dict_keys(ROOT / "newscrawler/core/crawler_dict_list.py", "CRAWLER_DICT") == names
    assert [msg for _, msg in repo_rules.registry_violations(ROOT)] == []
    assert repo_rules.FROZEN_REGISTRY == set()


def _uses(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == DEAD:
            yield node.lineno
        elif isinstance(node, ast.alias) and DEAD in (node.name, node.asname):
            yield getattr(node, "lineno", 0)
        elif isinstance(node, ast.Attribute) and node.attr == DEAD:
            yield node.lineno


def test_ac2_no_module_outside_experiments_defines_or_reads_web_url_dict():
    tracked = subprocess.run(["git", "ls-files", "*.py"], cwd=ROOT, capture_output=True, text=True).stdout
    hits = []
    for rel in tracked.split():
        if rel.startswith("scripts/experiments/") or not (ROOT / rel).is_file():
            continue
        tree = ast.parse((ROOT / rel).read_text(encoding="utf-8", errors="replace"))
        hits += [f"{rel}:{ln}" for ln in _uses(tree)]
    assert hits == []

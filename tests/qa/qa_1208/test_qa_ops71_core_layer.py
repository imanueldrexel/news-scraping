"""[QA] OPS-71 AC1: a new newscrawler/core -> infrastructure/application import is not named.

AC1 names `domain`/`core` -> `infrastructure`/`application`; repo_rules.layer_violations scans
newscrawler/domain only. The control (a domain leak) is named; the core leak is not.
"""
from pathlib import Path

import pytest

from newscrawler.tools import repo_rules


def _write(root, rel, text):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _clean_tree(root):
    ext = "newscrawler/domain/entities/extraction/"
    _write(root, ext + "website_name.py", 'from enum import Enum\n\nclass WebsiteName(Enum):\n    A = "A"\n')
    _write(root, ext + "url_data.py", 'import enum\n\nclass URL(enum.Enum):\n    A = "https://a/sitemap.xml"\n')
    _write(root, "newscrawler/core/crawler_dict_list.py", "CRAWLER_DICT = {\n    WebsiteName.A.value: ACrawler(),\n}\n")
    _write(root, "newscrawler/core/crawler_url_list.py", "WEB_URL_DICT = {\n    WebsiteName.A.value: URL.A.value,\n}\n")


@pytest.mark.parametrize(
    "rel, text",
    [
        ("newscrawler/domain/services/leak.py", "from newscrawler.infrastructure.x import Y\n"),  # control
        ("newscrawler/core/leak.py", "from newscrawler.infrastructure.x import Y\n"),
        ("newscrawler/core/leak2.py", "def f():\n    from newscrawler.application.app import run\n"),
    ],
)
def test_qa_ops71_core_layer_import_is_named(tmp_path, rel, text):
    _clean_tree(tmp_path)
    _write(tmp_path, rel, text)
    found = repo_rules.check_all(tmp_path, frozen=False)
    assert len(found) == 1, found
    assert "layer" in found[0] and Path(rel).name in found[0]

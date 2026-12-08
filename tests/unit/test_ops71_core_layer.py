"""OPS-71 B1 (#626): newscrawler/core -> infrastructure/application imports are linted like domain's."""
from pathlib import Path

import pytest

from newscrawler.tools import repo_rules


def _write(root, rel, text):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _clean_tree(root, crawler_dict="CRAWLER_DICT = {\n    WebsiteName.A.value: ACrawler(),\n}\n"):
    ext = "newscrawler/domain/entities/extraction/"
    _write(root, ext + "website_name.py", 'from enum import Enum\n\nclass WebsiteName(Enum):\n    A = "A"\n')
    _write(root, ext + "url_data.py", 'import enum\n\nclass URL(enum.Enum):\n    A = "https://a/sitemap.xml"\n')
    _write(root, "newscrawler/core/crawler_dict_list.py", crawler_dict)
    _write(root, "newscrawler/core/crawler_url_list.py", "WEB_URL_DICT = {\n    WebsiteName.A.value: URL.A.value,\n}\n")


@pytest.mark.parametrize("rel, text", [
    ("newscrawler/core/leak.py", "from newscrawler.infrastructure.x import Y\n"),
    ("newscrawler/core/leak2.py", "def f():\n    from newscrawler.application.app import run\n"),
    ("newscrawler/core/leak3.py", "import newscrawler.infrastructure.datasource.scrapers.a.a_crawler\n"),
])
def test_core_layer_import_is_named(tmp_path, rel, text):
    _clean_tree(tmp_path)
    _write(tmp_path, rel, text)
    found = repo_rules.check_all(tmp_path, frozen=False)
    assert len(found) == 1, found
    assert "layer: core imports" in found[0] and Path(rel).name in found[0], found


def test_scraper_registry_may_import_scrapers_only(tmp_path):
    scraper = "from newscrawler.infrastructure.datasource.scrapers.a.a_crawler import ACrawler\n"
    _clean_tree(tmp_path, scraper + "CRAWLER_DICT = {\n    WebsiteName.A.value: ACrawler(),\n}\n")
    assert repo_rules.check_all(tmp_path, frozen=False) == []
    _clean_tree(tmp_path, scraper + "from newscrawler.application.app import run\n"
                + "CRAWLER_DICT = {\n    WebsiteName.A.value: ACrawler(),\n}\n")
    found = repo_rules.check_all(tmp_path, frozen=False)
    assert len(found) == 1 and "crawler_dict_list.py" in found[0] and "application.app" in found[0], found
